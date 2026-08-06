"""
Jobs router — /api/jobs/{list, create, get, cancel, delete, events, download, output}
"""
from __future__ import annotations

import json
import mimetypes
import time
from pathlib import Path
from typing import Annotated, AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, StreamingResponse

from ..config import OUTPUT_DIR, UPLOAD_DIR, settings
from ..core.autosu_settings import AutoSuSettings
from ..db import jdump, jload
from ..deps import get_current_user
from ..models.job import (
    JobCreateResponse,
    JobDeleteResponse,
    JobEventsResponse,
    JobListResponse,
    JobOut,
)
from ..services import job_service, upload_service
from ..services.model_service import available_model_names
from ..services.upload_service import UploadError


router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("", response_model=JobListResponse)
def list_jobs(
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    status: str | None = Query(default=None, description="Filter by status (or '*' for all)"),
    mode: str | None = Query(default=None, description="Filter by mode (or '*' for all)"),
    date_from: str | None = Query(default=None, description="ISO date/time inclusive lower bound"),
    date_to: str | None = Query(default=None, description="ISO date/time exclusive upper bound (YYYY-MM-DD is bumped to next day)"),
    q: str | None = Query(default=None, description="Free-text search on filename or job id"),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="DESC"),
) -> JobListResponse:
    jobs, total = job_service.list_jobs(
        user_id=int(user["id"]),
        limit=limit,
        offset=offset,
        status_filter=status,
        mode_filter=mode,
        date_from=date_from,
        date_to=date_to,
        search=q,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return JobListResponse(jobs=[job_service.public_job(job) for job in jobs], total=total)


@router.get("/export.csv")
def export_csv(
    user: Annotated[dict, Depends(get_current_user)],
    status: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> Response:
    """Stream the filtered job list as a CSV download (no pagination)."""
    import csv
    import io
    from fastapi.responses import StreamingResponse
    jobs, _ = job_service.list_jobs(
        user_id=int(user["id"]),
        limit=10000,
        offset=0,
        status_filter=status,
        mode_filter=mode,
        date_from=date_from,
        date_to=date_to,
        search=q,
    )
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "job_id", "mode", "status", "filename", "size_bytes",
        "created_at", "started_at", "finished_at", "error",
        "output_count", "output_bytes",
    ])
    for j in jobs:
        w.writerow([
            j.id, j.mode, j.status, j.input_filename, j.input_size,
            j.created_at, j.started_at, j.finished_at, j.error,
            j.total_outputs, j.total_output_bytes,
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="autosu-jobs.csv"'},
    )


@router.post("/bulk-delete")
def bulk_delete(
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Delete many jobs at once. payload = {"ids": ["uuid", ...]}"""
    ids = payload.get("ids") or []
    if not isinstance(ids, list) or not ids:
        raise HTTPException(status_code=400, detail="ids must be a non-empty list")
    if len(ids) > 200:
        raise HTTPException(status_code=400, detail="max 200 ids per call")
    deleted, cancelled = job_service.bulk_delete_jobs([str(x) for x in ids], user_id=int(user["id"]))
    return {"ok": True, "deleted": deleted, "cancelled": cancelled}


@router.post("/{job_id}/rerun", response_model=JobCreateResponse)
def rerun(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> JobCreateResponse:
    """Clone an existing job (same input file + settings) and queue a new run."""
    new_job = job_service.rerun_job(job_id, user_id=int(user["id"]))
    if not new_job:
        raise HTTPException(status_code=404, detail="original job not found or input file gone")
    return JobCreateResponse(
        job=job_service.public_job(new_job),
        message=f"Re-queued from {job_id[:8]}",
    )


@router.get("/{job_id}/cues")
def get_cues(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Read the SRT cues for a job. Returns {"cues": [...]} or 404."""
    cues = job_service.get_cues(job_id, user_id=int(user["id"]))
    if cues is None:
        raise HTTPException(404, detail="no SRT cues found for this job")
    return {"cues": cues}


@router.put("/{job_id}/cues")
def save_cues(
    job_id: str,
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Overwrite the SRT cues. payload = {"cues": [{"index":1,"start":0,"end":1,"text":"..."}]}"""
    cues = payload.get("cues")
    if not isinstance(cues, list):
        raise HTTPException(400, detail="cues must be a list")
    ok = job_service.save_cues(job_id, cues, user_id=int(user["id"]))
    if not ok:
        raise HTTPException(404, detail="job not found or no SRT file")
    return {"ok": True, "count": len(cues)}


@router.get("/{job_id}/export.srt")
def export_srt(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> "Response":
    """Download the SRT cues as a file."""
    from fastapi.responses import FileResponse
    path = job_service.get_srt_path(job_id, user_id=int(user["id"]))
    if not path or not Path(path).exists():
        raise HTTPException(404, detail="no SRT cues for this job")
    return FileResponse(
        path,
        media_type="application/x-subrip",
        filename=f"{job_id[:8]}.srt",
    )


@router.get("/{job_id}/export.vtt")
def export_vtt(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> "Response":
    """Download the SRT cues converted to WebVTT."""
    cues = job_service.get_cues(job_id, user_id=int(user["id"]))
    if cues is None:
        raise HTTPException(404, detail="no SRT cues for this job")

    def fmt(sec: float) -> str:
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = int(sec % 60)
        ms = int(round((sec - int(sec)) * 1000))
        return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"

    lines = ["WEBVTT", ""]
    for c in cues:
        lines.append(str(c.get("index", "")))
        lines.append(f"{fmt(c['start'])} --> {fmt(c['end'])}")
        lines.append(c.get("text", ""))
        lines.append("")
    body = "\n".join(lines)
    return Response(
        content=body,
        media_type="text/vtt; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{job_id[:8]}.vtt"'},
    )


@router.post("/{job_id}/reburn")
def reburn(
    job_id: str,
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Re-burn the existing SRT cues with a new template (no re-transcribe).

    payload = {"subtitle_template_id": "neon"}
    """
    # The legacy implementation queued a complete ASR run while promising a
    # subtitle-only burn.  Fail closed until a true cue-preserving path exists.
    raise HTTPException(status_code=501, detail="reburn_not_available")


@router.post("", response_model=JobCreateResponse)
def create_job(
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> JobCreateResponse:
    """Create a job from an owner-scoped, completed opaque upload id."""
    upload_id = str(payload.get("upload_id", "")).strip()
    if not upload_id:
        raise HTTPException(status_code=400, detail="upload_id_required")
    raw_settings = payload.get("settings") or {}
    if not isinstance(raw_settings, dict):
        raise HTTPException(status_code=400, detail="settings_must_be_object")
    try:
        validated_settings = AutoSuSettings.from_dict(raw_settings).to_dict()
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="invalid_job_settings")
    if settings.app_env.strip().lower() in {"prod", "production"}:
        requested_model = str(validated_settings.get("model_name") or "").strip().lower()
        if requested_model not in available_model_names():
            raise HTTPException(status_code=422, detail="model_unavailable")
    user_id = int(user["id"])
    try:
        artifact = upload_service.claim_for_job(user_id=user_id, upload_id=upload_id)
    except UploadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code)
    job = None
    try:
        job = job_service.create_autosu_job(
            user_id=user_id,
            input_path=str(artifact.path),
            input_filename=artifact.filename,
            input_size=artifact.size,
            settings=validated_settings,
        )
        upload_service.mark_used(user_id=user_id, upload_id=upload_id, job_id=job.id)
    except Exception:
        if job is not None:
            job_service.cancel_job(job.id, user_id=user_id)
            job_service.delete_job(job.id, user_id=user_id)
        upload_service.release_claim(user_id=user_id, upload_id=upload_id)
        raise
    return JobCreateResponse(job=job_service.public_job(job))


@router.get("/{job_id}", response_model=JobOut)
def get_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> JobOut:
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return job_service.public_job(job)


@router.post("/{job_id}/cancel")
def cancel_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(status_code=404, detail="job_not_found")
    if job.status not in {"pending", "running"}:
        raise HTTPException(status_code=409, detail="job_not_cancellable")
    if not job_service.cancel_job(job_id, user_id=int(user["id"])):
        raise HTTPException(status_code=409, detail="job_state_changed")
    return {"ok": True, "job_id": job_id, "status": "cancelled"}


@router.delete("/{job_id}", response_model=JobDeleteResponse)
def delete_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> JobDeleteResponse:
    existing = job_service.get_job(job_id, user_id=int(user["id"]))
    if not existing:
        raise HTTPException(status_code=404, detail="job not found")
    if existing.status in {"pending", "running"}:
        raise HTTPException(status_code=409, detail="cancel_job_before_delete")
    deleted, cancelled = job_service.delete_job(job_id, user_id=int(user["id"]))
    if not deleted:
        raise HTTPException(status_code=404, detail="job not found")
    msg_parts = []
    if cancelled:
        msg_parts.append("cancelled running job")
    if deleted:
        msg_parts.append("deleted job")
    return JobDeleteResponse(
        ok=True,
        deleted=deleted,
        cancelled=cancelled,
        message="; ".join(msg_parts) or "done",
    )


@router.get("/{job_id}/events", response_model=JobEventsResponse)
def get_events(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = Query(default=200, ge=1, le=1000),
) -> JobEventsResponse:
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    rows = job_service.get_events(job_id, limit=limit)
    return JobEventsResponse(
        job_id=job_id,
        events=[
            {
                "id": int(r["id"]),
                "ts": str(r["ts"]),
                "level": str(r.get("level", "info")),
                "message": str(r["message"]),
            }
            for r in rows
        ],
    )


@router.get("/{job_id}/events/stream")
async def stream_events(
    job_id: str,
    request: Request,
) -> StreamingResponse:
    """Server-Sent Events stream of live job progress.

    Emits:
    - "ping" every 15s (keeps the connection alive)
    - "progress" when progress_pct changes
    - "event" for new log events
    - "done" / "error" when job finishes
    - "cancelled" if job gets cancelled

    Auth: Authorization bearer header. Tokens are never accepted in URLs.
    """
    from ..security import decode_access_token
    from ..db import get_connection as _get_conn

    user: dict | None = None
    # 1. Authorization header (normal fetch/curl)
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        payload = decode_access_token(auth.split(" ", 1)[1].strip())
        if payload:
            uid = int(payload.get("sub", 0))
            if uid:
                conn = _get_conn()
                row = conn.execute(
                    "SELECT id, email, display_name, role, plan, status, created_at, updated_at "
                    "FROM users WHERE id = ?", (uid,),
                ).fetchone()
                if row and str(row["status"]).lower() != "suspended":
                    user = dict(row)
    if not user:
        raise HTTPException(status_code=401, detail="unauthorized")
    # Verify ownership
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")

    async def event_gen() -> AsyncGenerator[bytes, None]:
        last_pct = -1
        last_event_id = 0
        last_status = ""
        try:
            while True:
                if await request.is_disconnected():
                    return
                j = job_service.get_job(job_id, user_id=int(user["id"]))
                if not j:
                    yield _sse("error", {"message": "job not found"})
                    return
                if j.progress_pct != last_pct:
                    yield _sse(
                        "progress",
                        {
                            "pct": j.progress_pct,
                            "msg": j.progress_msg,
                            "status": j.status,
                        },
                    )
                    last_pct = j.progress_pct
                # fetch events newer than last_event_id
                evs = job_service.get_events(job_id, limit=50)
                for ev in evs:
                    ev_id = int(ev["id"])
                    if ev_id > last_event_id:
                        yield _sse(
                            "event",
                            {
                                "id": ev_id,
                                "ts": ev["ts"],
                                "level": ev["level"],
                                "message": ev["message"],
                            },
                        )
                        last_event_id = ev_id
                if j.status in ("done", "error", "cancelled") and j.status != last_status:
                    yield _sse(
                        "finished",
                        {
                            "status": j.status,
                            "outputs": [Path(value).name for value in j.output_paths],
                            "error": j.error,
                        },
                    )
                    last_status = j.status
                    return
                last_status = j.status
                yield _sse("ping", {"ts": int(time.time())})
                await asyncio_sleep(1.0)
        except asyncio_cancelled_error():
            return

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def _sse(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
import asyncio
from asyncio import sleep as asyncio_sleep
from asyncio import CancelledError as asyncio_cancelled_error


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
        return True
    except (FileNotFoundError, OSError, ValueError):
        return False


def _media_type(path: Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


@router.get("/{job_id}/input")
def stream_input(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> FileResponse:
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    path = Path(job.input_path)
    if not _is_within(path, UPLOAD_DIR):
        raise HTTPException(status_code=410, detail="input file unavailable")
    return FileResponse(path=str(path), media_type=_media_type(path), filename=job.input_filename)


@router.get("/{job_id}/download")
def download_outputs(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> FileResponse:
    """Download the job's outputs (zip if multiple, single MP4 if one)."""
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if job.status != "done":
        raise HTTPException(status_code=409, detail=f"job status is {job.status}, not done")
    if not job.output_paths:
        raise HTTPException(status_code=404, detail="no output files")
    if len(job.output_paths) == 1:
        path = Path(job.output_paths[0])
        if not _is_within(path, OUTPUT_DIR):
            raise HTTPException(status_code=410, detail="output file gone")
        return FileResponse(
            path=str(path),
            media_type=_media_type(path),
            filename=path.name,
        )
    # Multiple files → zip on the fly
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in job.output_paths:
            src = Path(p)
            if not _is_within(src, OUTPUT_DIR):
                continue
            zf.write(src, arcname=src.name)
    buf.seek(0)
    from fastapi.responses import Response

    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="autosu-{job_id[:8]}.zip"',
        },
    )


@router.get("/{job_id}/output/{name}")
def download_single_output(
    job_id: str,
    name: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> FileResponse:
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    for p in job.output_paths:
        if Path(p).name == name:
            path = Path(p)
            if not _is_within(path, OUTPUT_DIR):
                raise HTTPException(status_code=410, detail="output file gone")
            return FileResponse(
                path=str(path),
                media_type=_media_type(path),
                filename=name,
            )
    raise HTTPException(status_code=404, detail="output not found")
