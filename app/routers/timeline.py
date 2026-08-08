"""
Timeline Studio — batch of up to 5 video clips.
Upload → waveform preview → subtitle (Pathumma + M3) → edit → export.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from ..config import OUTPUT_DIR, UPLOAD_DIR
from ..db import DB_BACKEND, _split_statements, _utc_now, get_connection, jload, jdump, row_to_dict, transaction
from ..deps import get_current_user
from ..models.timeline import TimelineJobCreate, TimelineJobOut, TimelineClipOut, TimelineSubtitleUpdate, TimelineExportRequest
from ..core.autosu_engine import run_autosu_on_outputs
from ..core.autosu_settings import AutoSuSettings, load_autosu_settings

router = APIRouter(prefix="/api/timeline", tags=["timeline"])

# Constants
MAX_CLIPS_PER_JOB = 5
TIMELINE_DIR_NAME = "timeline"
TIMELINE_UPLOAD_SUBDIR = "uploads"
TIMELINE_OUTPUT_SUBDIR = "outputs"


# ----- helpers -----

def _timeline_root(user_id: int) -> Path:
    return UPLOAD_DIR / str(user_id) / TIMELINE_DIR_NAME


def _clip_dir(user_id: int, job_id: str, clip_idx: int) -> Path:
    return _timeline_root(user_id) / job_id / f"clip_{clip_idx:02d}"


def _clip_video_path(user_id: int, job_id: str, clip_idx: int, filename: str) -> Path:
    return _clip_dir(user_id, job_id, clip_idx) / filename


def _timeline_output_dir(user_id: int, job_id: str) -> Path:
    p = _timeline_root(user_id) / job_id / TIMELINE_OUTPUT_SUBDIR
    p.mkdir(parents=True, exist_ok=True)
    return p


def _make_job_id() -> str:
    return uuid.uuid4().hex[:24]


def _ensure_timeline_schema() -> None:
    """Idempotent: create timeline_jobs + timeline_clips tables if missing."""
    with get_connection() as conn:
        # Use proper schema per backend
        if DB_BACKEND == "mysql":
            sql = """
            CREATE TABLE IF NOT EXISTS timeline_jobs (
                id              VARCHAR(64) PRIMARY KEY,
                user_id         INT NOT NULL,
                status          VARCHAR(32) NOT NULL,
                total_clips     INT NOT NULL DEFAULT 0,
                processed_clips INT NOT NULL DEFAULT 0,
                settings_json   TEXT NOT NULL,
                error           TEXT NOT NULL,
                created_at      VARCHAR(64) NOT NULL,
                updated_at      VARCHAR(64) NOT NULL,
                started_at      VARCHAR(64) NOT NULL,
                finished_at     VARCHAR(64) NOT NULL,
                INDEX idx_timeline_jobs_user (user_id, created_at)
            );
            CREATE TABLE IF NOT EXISTS timeline_clips (
                id           VARCHAR(64) PRIMARY KEY,
                job_id       VARCHAR(64) NOT NULL,
                user_id      INT NOT NULL,
                clip_index   INT NOT NULL,
                filename     TEXT NOT NULL,
                file_path    TEXT NOT NULL,
                file_size    BIGINT NOT NULL DEFAULT 0,
                duration_sec DOUBLE NOT NULL DEFAULT 0,
                status       VARCHAR(32) NOT NULL,
                srt_path     TEXT NOT NULL,
                ass_path     TEXT NOT NULL,
                output_path  TEXT NOT NULL,
                cues_json    TEXT NOT NULL,
                error        TEXT NOT NULL,
                created_at   VARCHAR(64) NOT NULL,
                updated_at   VARCHAR(64) NOT NULL,
                INDEX idx_timeline_clips_job (job_id, clip_index)
            );
            """
        else:
            sql = """
            CREATE TABLE IF NOT EXISTS timeline_jobs (
                id              TEXT PRIMARY KEY,
                user_id         INTEGER NOT NULL,
                status          TEXT NOT NULL,
                total_clips     INTEGER NOT NULL DEFAULT 0,
                processed_clips INTEGER NOT NULL DEFAULT 0,
                settings_json   TEXT NOT NULL DEFAULT '{}',
                error           TEXT NOT NULL DEFAULT '',
                created_at      TEXT NOT NULL,
                updated_at      TEXT NOT NULL DEFAULT '',
                started_at      TEXT NOT NULL DEFAULT '',
                finished_at     TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS timeline_clips (
                id           TEXT PRIMARY KEY,
                job_id       TEXT NOT NULL,
                user_id      INTEGER NOT NULL,
                clip_index   INTEGER NOT NULL,
                filename     TEXT NOT NULL DEFAULT '',
                file_path    TEXT NOT NULL DEFAULT '',
                file_size    INTEGER NOT NULL DEFAULT 0,
                duration_sec REAL NOT NULL DEFAULT 0,
                status       TEXT NOT NULL,
                srt_path     TEXT NOT NULL DEFAULT '',
                ass_path     TEXT NOT NULL DEFAULT '',
                output_path  TEXT NOT NULL DEFAULT '',
                cues_json    TEXT NOT NULL DEFAULT '[]',
                error        TEXT NOT NULL DEFAULT '',
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_timeline_jobs_user ON timeline_jobs(user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_timeline_clips_job ON timeline_clips(job_id, clip_index);
            """
        if hasattr(conn, "executescript"):
            conn.executescript(sql)
        else:
            for stmt in _split_statements(sql):
                if stmt.strip():
                    conn.execute(stmt)


def _row_to_job(row: Any) -> TimelineJobOut:
    clips: list[TimelineClipOut] = []
    with get_connection() as conn:
        clip_rows = conn.execute(
            "SELECT * FROM timeline_clips WHERE job_id = %s ORDER BY clip_index",
            (row["id"],)
        ).fetchall()
    for cr in clip_rows:
        clips.append(_row_to_clip(cr))
    return TimelineJobOut(
        id=str(row["id"]),
        user_id=int(row["user_id"]),
        status=str(row["status"] or "created"),
        total_clips=int(row["total_clips"] or 0),
        processed_clips=int(row["processed_clips"] or 0),
        settings=jload(row["settings_json"], {}) if "settings_json" in row.keys() else {},
        error=str(row["error"] or ""),
        created_at=str(row["created_at"] or ""),
        updated_at=str(row["updated_at"] or ""),
        started_at=str(row["started_at"] or ""),
        finished_at=str(row["finished_at"] or ""),
        clips=clips,
    )


def _row_to_clip(row: Any) -> TimelineClipOut:
    return TimelineClipOut(
        id=str(row["id"]),
        job_id=str(row["job_id"]),
        clip_index=int(row["clip_index"] or 0),
        filename=str(row["filename"] or ""),
        file_size=int(row["file_size"] or 0),
        duration_sec=float(row["duration_sec"] or 0),
        status=str(row["status"] or "pending"),
        srt_path=str(row["srt_path"] or ""),
        ass_path=str(row["ass_path"] or ""),
        output_path=str(row["output_path"] or ""),
        cues=jload(row["cues_json"], []) if "cues_json" in row.keys() else [],
        error=str(row["error"] or ""),
    )


def _get_video_duration(path: Path) -> float:
    """Use ffprobe to get video duration in seconds."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=30
        )
        return float(result.stdout.strip() or 0.0)
    except Exception:
        return 0.0


# ----- API endpoints -----

@router.post("/jobs", response_model=TimelineJobOut)
def create_timeline_job(
    payload: TimelineJobCreate,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineJobOut:
    """Create a new Timeline Studio job (up to 5 clips)."""
    _ensure_timeline_schema()
    user_id = int(user["id"])
    settings = payload.settings or {}
    now = _utc_now()
    job_id = _make_job_id()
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
    """List user's timeline jobs."""
    _ensure_timeline_schema()
    user_id = int(user["id"])
    rows = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE user_id = %s ORDER BY created_at DESC LIMIT %s",
        (user_id, limit),
    ).fetchall()
    return [_row_to_job(r) for r in rows]


@router.get("/jobs/{job_id}", response_model=TimelineJobOut)
def get_timeline_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineJobOut:
    """Get timeline job + all clips."""
    _ensure_timeline_schema()
    user_id = int(user["id"])
    row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Job not found")
    return _row_to_job(row)


@router.post("/jobs/{job_id}/upload")
async def upload_clip(
    job_id: str,
    file: UploadFile = File(...),
    clip_index: int = Query(..., ge=0, lt=MAX_CLIPS_PER_JOB),
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineClipOut:
    """Upload one clip (up to 5 per job). clip_index=0..4"""
    _ensure_timeline_schema()
    user_id = int(user["id"])
    # Verify job
    job_row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not job_row:
        raise HTTPException(404, "Job not found")
    if job_row["status"] not in ("created",):
        raise HTTPException(400, f"Cannot upload in status: {job_row['status']}")

    # Save file
    clip_dir = _clip_dir(user_id, job_id, clip_index)
    clip_dir.mkdir(parents=True, exist_ok=True)
    # Clear any previous file
    for old in clip_dir.glob("*"):
        if old.is_file():
            old.unlink()
    safe_name = (file.filename or f"clip_{clip_index}.mp4").replace("/", "_").replace("..", "_")
    file_path = clip_dir / safe_name
    content = await file.read()
    file_path.write_bytes(content)
    duration = _get_video_duration(file_path)

    # Insert/replace clip row
    now = _utc_now()
    clip_id = uuid.uuid4().hex
    with transaction() as conn:
        # Delete existing clip at this index (replace)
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
        # Update total_clips count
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
    _ensure_timeline_schema()
    user_id = int(user["id"])
    with get_connection() as conn:
        # Verify ownership
        job_row = conn.execute(
            "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
        ).fetchone()
        if not job_row:
            raise HTTPException(404, "Job not found")
        conn.execute(
            "DELETE FROM timeline_clips WHERE job_id = %s AND clip_index = %s AND user_id = %s",
            (job_id, clip_index, user_id),
        )
        # Update total
        conn.execute(
            "UPDATE timeline_jobs SET updated_at = %s, total_clips = (SELECT COUNT(*) FROM timeline_clips WHERE job_id = %s) WHERE id = %s",
            (_utc_now(), job_id, job_id),
        )
    # Remove files
    clip_dir = _clip_dir(user_id, job_id, clip_index)
    if clip_dir.exists():
        shutil.rmtree(clip_dir, ignore_errors=True)
    return {"ok": True}


@router.post("/jobs/{job_id}/process", response_model=TimelineJobOut)
def process_all_clips(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineJobOut:
    """Start processing all clips: Pathumma ASR + M3 spellfix + burn subtitles."""
    _ensure_timeline_schema()
    user_id = int(user["id"])
    # Use one connection for the whole operation (MySQL REPEATABLE READ safe)
    with transaction() as conn:
        # Get job
        job_row = conn.execute(
            "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
        ).fetchone()
        if not job_row:
            raise HTTPException(404, "Job not found")
        if job_row["status"] not in ("created", "done", "error"):
            raise HTTPException(400, f"Job in status: {job_row['status']}")
        # Get clips
        clip_rows = conn.execute(
            "SELECT * FROM timeline_clips WHERE job_id = %s ORDER BY clip_index",
            (job_id,),
        ).fetchall()
        if not clip_rows:
            raise HTTPException(400, "No clips to process")
        # Update job status
        now = _utc_now()
        conn.execute(
            "UPDATE timeline_jobs SET status = 'processing', started_at = %s, updated_at = %s, processed_clips = 0 WHERE id = %s",
            (now, now, job_id),
        )
        for c in clip_rows:
            conn.execute(
                "UPDATE timeline_clips SET status = 'processing', updated_at = %s WHERE id = %s",
                (now, c["id"]),
            )

    # Process each clip synchronously (sequential) - commit between clips
    settings = jload(job_row["settings_json"], {}) if "settings_json" in job_row.keys() else {}
    settings_obj = AutoSuSettings.from_dict(settings)

    output_root = _timeline_output_dir(user_id, job_id)
    processed = 0
    for c in clip_rows:
        clip_idx = int(c["clip_index"])
        input_path = Path(c["file_path"])
        if not input_path.exists():
            with transaction() as conn2:
                conn2.execute(
                    "UPDATE timeline_clips SET status = 'error', error = 'file missing', updated_at = %s WHERE id = %s",
                    (_utc_now(), c["id"]),
                )
            continue
        try:
            result = run_autosu_on_outputs(
                [str(input_path)],
                settings_obj,
                output_root=output_root / f"clip_{clip_idx:02d}",
            )
            # Parse result: result is dict with 'cues' list of (start, end, text)
            cues: list[tuple[float, float, str]] = []
            for r in result.get("results", []):
                for cue in r.get("cues", []):
                    cues.append((float(cue[0]), float(cue[1]), str(cue[2])))
            cues_json = json.dumps(cues, ensure_ascii=False)
            srt_path = str(output_root / f"clip_{clip_idx:02d}" / "input.srt")
            ass_path = str(output_root / f"clip_{clip_idx:02d}" / "input.ass")
            mp4_path = str(output_root / f"clip_{clip_idx:02d}" / "input_burned.mp4")
            with transaction() as conn:
                conn.execute(
                    "UPDATE timeline_clips SET "
                    "status = 'done', cues_json = %s, srt_path = %s, ass_path = %s, output_path = %s, "
                    "updated_at = %s "
                    "WHERE id = %s",
                    (cues_json, srt_path, ass_path, mp4_path, _utc_now(), c["id"]),
                )
            processed += 1
        except Exception as e:
            with transaction() as conn:
                conn.execute(
                    "UPDATE timeline_clips SET status = 'error', error = %s, updated_at = %s WHERE id = %s",
                    (str(e)[:500], _utc_now(), c["id"]),
                )

    # Mark job done
    final_status = "done" if processed > 0 else "error"
    err = "" if processed == len(clip_rows) else f"Only {processed}/{len(clip_rows)} clips processed"
    with transaction() as conn:
        conn.execute(
            "UPDATE timeline_jobs SET status = %s, processed_clips = %s, finished_at = %s, updated_at = %s, error = %s WHERE id = %s",
            (final_status, processed, _utc_now(), _utc_now(), err, job_id),
        )
    # Return constructed (avoid cross-connection SELECT)
    return TimelineJobOut(
        id=job_id,
        user_id=user_id,
        status=final_status,
        total_clips=len(clip_rows),
        processed_clips=processed,
        settings=settings,
        error=err,
        created_at=str(job_row.get("created_at", "")),
        updated_at=_utc_now(),
        started_at=str(job_row.get("started_at", "")),
        finished_at=_utc_now(),
    )


@router.put("/jobs/{job_id}/clips/{clip_index}/subtitles", response_model=TimelineClipOut)
def update_clip_subtitles(
    job_id: str,
    clip_index: int,
    payload: TimelineSubtitleUpdate,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineClipOut:
    """Update subtitles for one clip (manual edit)."""
    _ensure_timeline_schema()
    user_id = int(user["id"])
    # Verify ownership
    job_row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not job_row:
        raise HTTPException(404, "Job not found")
    # Get clip
    clip_row = get_connection().execute(
        "SELECT * FROM timeline_clips WHERE job_id = %s AND clip_index = %s",
        (job_id, clip_index),
    ).fetchone()
    if not clip_row:
        raise HTTPException(404, "Clip not found")
    # Update cues
    cues = payload.cues
    cues_json = json.dumps(cues, ensure_ascii=False)
    with get_connection() as conn:
        conn.execute(
            "UPDATE timeline_clips SET cues_json = %s, updated_at = %s WHERE id = %s",
            (cues_json, _utc_now(), clip_row["id"]),
        )
    # Re-fetch
    with get_connection() as conn3:
        new_row = conn3.execute(
            "SELECT * FROM timeline_clips WHERE id = %s", (clip_row["id"],)
        ).fetchone()
    return _row_to_clip(new_row)


@router.post("/jobs/{job_id}/clips/{clip_index}/reburn", response_model=TimelineClipOut)
def reburn_clip(
    job_id: str,
    clip_index: int,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> TimelineClipOut:
    """Re-burn subtitles with current cues (no re-transcribe)."""
    _ensure_timeline_schema()
    user_id = int(user["id"])
    # Verify ownership
    job_row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not job_row:
        raise HTTPException(404, "Job not found")
    # Get clip
    clip_row = get_connection().execute(
        "SELECT * FROM timeline_clips WHERE job_id = %s AND clip_index = %s",
        (job_id, clip_index),
    ).fetchone()
    if not clip_row:
        raise HTTPException(404, "Clip not found")
    if not clip_row["file_path"]:
        raise HTTPException(400, "Clip has no video file")
    input_path = Path(clip_row["file_path"])
    settings = jload(job_row["settings_json"], {}) if "settings_json" in job_row.keys() else {}
    settings_obj = AutoSuSettings.from_dict(settings)
    output_root = _timeline_output_dir(user_id, job_id) / f"clip_{clip_index:02d}"
    try:
        # Re-write SRT with new cues
        cues = jload(clip_row["cues_json"], [])
        if not cues:
            raise HTTPException(400, "No cues to burn")
        srt_path = output_root / "input.srt"
        srt_path.parent.mkdir(parents=True, exist_ok=True)
        with open(srt_path, "w", encoding="utf-8") as f:
            for i, (start, end, text) in enumerate(cues, 1):
                def fmt(t):
                    h = int(t // 3600)
                    m = int((t % 3600) // 60)
                    s = t % 60
                    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")
                f.write(f"{i}\n{fmt(start)} --> {fmt(end)}\n{text}\n\n")
        # Use the autosu engine to burn
        result = run_autosu_on_outputs(
            [str(input_path)],
            settings_obj,
            output_root=output_root,
        )
        new_mp4 = str(output_root / "input_burned.mp4")
        with transaction() as conn:
            conn.execute(
                "UPDATE timeline_clips SET status = 'done', output_path = %s, updated_at = %s WHERE id = %s",
                (new_mp4, _utc_now(), clip_row["id"]),
            )
        new_row = get_connection().execute(
            "SELECT * FROM timeline_clips WHERE id = %s", (clip_row["id"],)
        ).fetchone()
        return _row_to_clip(new_row)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Re-burn failed: {e}")


@router.delete("/jobs/{job_id}")
def delete_timeline_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)] = ...,
) -> dict:
    """Delete entire timeline job + files."""
    _ensure_timeline_schema()
    user_id = int(user["id"])
    job_row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not job_row:
        raise HTTPException(404, "Job not found")
    with get_connection() as conn:
        conn.execute("DELETE FROM timeline_clips WHERE job_id = %s", (job_id,))
        conn.execute("DELETE FROM timeline_jobs WHERE id = %s", (job_id,))
    # Remove files
    job_dir = _timeline_root(user_id) / job_id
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
    _ensure_timeline_schema()
    user_id = int(user["id"])
    job_row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not job_row:
        raise HTTPException(404, "Job not found")
    # Try to find file in clip outputs
    for clip_row in get_connection().execute(
        "SELECT * FROM timeline_clips WHERE job_id = %s", (job_id,)
    ).fetchall():
        clip_idx = int(clip_row["clip_index"])
        # Look in clip output dir
        candidates = [
            _timeline_output_dir(user_id, job_id) / f"clip_{clip_idx:02d}" / filename,
        ]
        for cand in candidates:
            if cand.exists() and cand.is_file():
                return FileResponse(str(cand), filename=filename)
    raise HTTPException(404, "File not found")
