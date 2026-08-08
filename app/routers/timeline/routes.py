"""Timeline Studio — HTTP routes.

All endpoints under /api/timeline.
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from ...core.autosu_settings import AutoSuSettings
from ...db import _utc_now, get_connection, jdump, transaction
from ...deps import get_current_user
from ...models.timeline import (
    TimelineClipOut,
    TimelineJobCreate,
    TimelineJobOut,
    TimelineSubtitleUpdate,
)
from ._helpers import (
    MAX_CLIPS_PER_JOB,
    clip_dir,
    ensure_schema,
    get_video_duration,
    make_job_id,
    row_to_clip,
    row_to_job,
    timeline_output_dir,
    timeline_root,
)
from .logic import process_all_clips, reburn_clip

router = APIRouter(prefix="/api/timeline", tags=["timeline"])


# ---------------------------------------------------------------------------
# Jobs CRUD
# ---------------------------------------------------------------------------
@router.post("/jobs", response_model=TimelineJobOut)
def create_timeline_job(
    payload: TimelineJobCreate,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineJobOut:
    """Create a new Timeline Studio job (up to 5 clips)."""
    ensure_schema()
    user_id = int(user["id"])
    settings = payload.settings or {}
    now = _utc_now()
    job_id = make_job_id()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO timeline_jobs (id, user_id, status, total_clips, settings_json, created_at, updated_at) "
            "VALUES (%s, %s, 'created', 0, %s, %s, %s)",
            (job_id, user_id, jdump(settings), now, now),
        )
    return TimelineJobOut(
        id=job_id,
        user_id=user_id,
        status="created",
        total_clips=0,
        processed_clips=0,
        settings=settings,
        error="",
        created_at=now,
        updated_at=now,
        started_at="",
        finished_at="",
    )


@router.get("/jobs", response_model=list[TimelineJobOut])
def list_timeline_jobs(
    user: Annotated[dict, Depends(get_current_user)] = ...,
    limit: int = Query(20, ge=1, le=100),
) -> list[TimelineJobOut]:
    """List user's timeline jobs, newest first."""
    ensure_schema()
    user_id = int(user["id"])
    rows = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE user_id = %s ORDER BY created_at DESC LIMIT %s",
        (user_id, limit),
    ).fetchall()
    return [row_to_job(r) for r in rows]


@router.get("/jobs/{job_id}", response_model=TimelineJobOut)
def get_timeline_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineJobOut:
    """Get timeline job + all clips."""
    ensure_schema()
    user_id = int(user["id"])
    row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Job not found")
    return row_to_job(row)


# ---------------------------------------------------------------------------
# Upload / delete clips
# ---------------------------------------------------------------------------
@router.post("/jobs/{job_id}/upload", response_model=TimelineClipOut)
async def upload_clip(
    job_id: str,
    file: UploadFile = File(...),
    clip_index: int = Query(..., ge=0, lt=MAX_CLIPS_PER_JOB),
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineClipOut:
    """Upload one clip (up to 5 per job). clip_index=0..4."""
    ensure_schema()
    user_id = int(user["id"])
    from ._helpers import verify_job_ownership
    job_row = verify_job_ownership(job_id, user_id, statuses=("created",))
    if not job_row:
        raise HTTPException(404, "Job not found")
    if job_row["status"] not in ("created",):
        raise HTTPException(400, f"Cannot upload in status: {job_row['status']}")
    # Save file
    cdir = clip_dir(user_id, job_id, clip_index)
    cdir.mkdir(parents=True, exist_ok=True)
    for old in cdir.glob("*"):
        if old.is_file():
            old.unlink()
    safe_name = (file.filename or f"clip_{clip_index}.mp4").replace("/", "_").replace("..", "_")
    file_path = cdir / safe_name
    content = await file.read()
    file_path.write_bytes(content)
    duration = get_video_duration(file_path)
    now = _utc_now()
    clip_id = uuid.uuid4().hex
    with transaction() as conn:
        conn.execute(
            "DELETE FROM timeline_clips WHERE job_id = %s AND clip_index = %s",
            (job_id, clip_index),
        )
        conn.execute(
            "INSERT INTO timeline_clips "
            "(id, job_id, user_id, clip_index, filename, file_path, file_size, duration_sec, status, created_at, updated_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'uploaded', %s, %s)",
            (clip_id, job_id, user_id, clip_index, safe_name, str(file_path),
             len(content), duration, now, now),
        )
        conn.execute(
            "UPDATE timeline_jobs SET updated_at = %s, total_clips = ("
            "SELECT COUNT(*) FROM timeline_clips WHERE job_id = %s) WHERE id = %s",
            (now, job_id, job_id),
        )
    return TimelineClipOut(
        id=clip_id,
        job_id=job_id,
        clip_index=clip_index,
        filename=safe_name,
        file_size=len(content),
        duration_sec=duration,
        status="uploaded",
        cues=[],
        output_path="",
        error="",
    )


@router.delete("/jobs/{job_id}/clips/{clip_index}")
def delete_clip(
    job_id: str,
    clip_index: int,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> dict:
    """Remove one clip from the job."""
    ensure_schema()
    user_id = int(user["id"])
    with transaction() as conn:
        job_row = conn.execute(
            "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
        ).fetchone()
        if not job_row:
            raise HTTPException(404, "Job not found")
        conn.execute(
            "DELETE FROM timeline_clips WHERE job_id = %s AND clip_index = %s AND user_id = %s",
            (job_id, clip_index, user_id),
        )
        conn.execute(
            "UPDATE timeline_jobs SET updated_at = %s, total_clips = ("
            "SELECT COUNT(*) FROM timeline_clips WHERE job_id = %s) WHERE id = %s",
            (_utc_now(), job_id, job_id),
        )
    cdir = clip_dir(user_id, job_id, clip_index)
    if cdir.exists():
        shutil.rmtree(cdir, ignore_errors=True)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Process / edit
# ---------------------------------------------------------------------------
@router.post("/jobs/{job_id}/process", response_model=TimelineJobOut)
def process_endpoint(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineJobOut:
    """Start processing all clips: AI transcription + burn subtitles."""
    try:
        return process_all_clips(int(user["id"]), job_id)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.put("/jobs/{job_id}/clips/{clip_index}/subtitles", response_model=TimelineClipOut)
def update_clip_subtitles(
    job_id: str,
    clip_index: int,
    payload: TimelineSubtitleUpdate,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineClipOut:
    """Update subtitles for one clip (manual edit)."""
    ensure_schema()
    user_id = int(user["id"])
    job_row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not job_row:
        raise HTTPException(404, "Job not found")
    clip_row = get_connection().execute(
        "SELECT * FROM timeline_clips WHERE job_id = %s AND clip_index = %s",
        (job_id, clip_index),
    ).fetchone()
    if not clip_row:
        raise HTTPException(404, "Clip not found")
    cues = payload.cues
    cues_json = json.dumps(cues, ensure_ascii=False)
    with transaction() as conn:
        conn.execute(
            "UPDATE timeline_clips SET cues_json = %s, updated_at = %s WHERE id = %s",
            (cues_json, _utc_now(), clip_row["id"]),
        )
        new_row = conn.execute(
            "SELECT * FROM timeline_clips WHERE id = %s", (clip_row["id"],)
        ).fetchone()
    return row_to_clip(new_row)


@router.post("/jobs/{job_id}/clips/{clip_index}/reburn", response_model=TimelineClipOut)
def reburn_endpoint(
    job_id: str,
    clip_index: int,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineClipOut:
    """Re-burn subtitles with current cues (no re-transcribe)."""
    try:
        new_row = reburn_clip(int(user["id"]), job_id, clip_index)
        return row_to_clip(new_row)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------------------
# Job / file management
# ---------------------------------------------------------------------------
@router.delete("/jobs/{job_id}")
def delete_timeline_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> dict:
    """Delete entire timeline job + files."""
    ensure_schema()
    user_id = int(user["id"])
    job_row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not job_row:
        raise HTTPException(404, "Job not found")
    with transaction() as conn:
        conn.execute("DELETE FROM timeline_clips WHERE job_id = %s", (job_id,))
        conn.execute("DELETE FROM timeline_jobs WHERE id = %s", (job_id,))
    job_dir = timeline_root(user_id) / job_id
    if job_dir.exists():
        shutil.rmtree(job_dir, ignore_errors=True)
    return {"ok": True}


@router.get("/jobs/{job_id}/download/{filename}")
def download_clip(
    job_id: str,
    filename: str,
    user: Annotated[dict, Depends(get_current_user)] = ...,
):
    """Download a processed clip output."""
    ensure_schema()
    user_id = int(user["id"])
    job_row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not job_row:
        raise HTTPException(404, "Job not found")
    for clip_row in get_connection().execute(
        "SELECT * FROM timeline_clips WHERE job_id = %s", (job_id,)
    ).fetchall():
        clip_idx = int(clip_row["clip_index"])
        cand = timeline_output_dir(user_id, job_id) / f"clip_{clip_idx:02d}" / filename
        if cand.exists() and cand.is_file():
            return FileResponse(str(cand), filename=filename)
    raise HTTPException(404, "File not found")
