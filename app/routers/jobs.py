"""
Jobs router — /api/jobs/{list, create, get, cancel, delete, events, download, output}
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Annotated, AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, StreamingResponse

from ..db import jdump, jload
from ..deps import get_current_user
from ..models.job import (
    JobCreateResponse,
    JobDeleteResponse,
    JobEventsResponse,
    JobListResponse,
    JobOut,
)
from ..services import job_service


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
    return JobListResponse(jobs=jobs, total=total)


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
        job=new_job,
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
    new_template = payload.get("subtitle_template_id")
    if not new_template:
        raise HTTPException(400, detail="subtitle_template_id required")
    orig = job_service.get_job(job_id, user_id=int(user["id"]))
    if not orig:
        raise HTTPException(404, detail="original job not found")
    if not orig.input_path or not Path(orig.input_path).exists():
        raise HTTPException(404, detail="input file gone")
    new_settings = jload(orig.settings, default={}) or {}
    new_settings["subtitle_template_id"] = new_template
    new_job = job_service.rerun_job(job_id, user_id=int(user["id"]))
    if not new_job:
        raise HTTPException(500, detail="failed to queue re-burn")
    # Patch settings on the new job
    from ..db import transaction
    with transaction() as conn:
        conn.execute(
            "UPDATE jobs SET settings_json = ? WHERE id = ?",
            (jdump(new_settings), new_job.id),
        )
    refreshed = job_service.get_job(new_job.id, user_id=int(user["id"]))
    return {
        "ok": True,
        "job_id": new_job.id,
        "message": f"Re-burning with template '{new_template}'",
        "job": (refreshed or new_job).model_dump() if refreshed else None,
    }


@router.post("", response_model=JobCreateResponse)
def create_job(
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> JobCreateResponse:
    """Create a new autosu_only job. Caller must have already uploaded the file
    via /api/uploads/{upload_id}/complete (which returns input_path + filename)."""
    required = ("input_path", "input_filename")
    for key in required:
        if not payload.get(key):
            raise HTTPException(status_code=400, detail=f"missing required field: {key}")
    input_path = str(payload["input_path"])
    if not Path(input_path).exists():
        raise HTTPException(status_code=400, detail=f"input file not found: {input_path}")
    input_filename = str(payload["input_filename"])
    input_size = int(payload.get("input_size", 0))
    settings = dict(payload.get("settings") or {})
    job = job_service.create_autosu_job(
        user_id=int(user["id"]),
        input_path=input_path,
        input_filename=input_filename,
        input_size=input_size,
        settings=settings,
    )
    return JobCreateResponse(job=job)


@router.get("/{job_id}", response_model=JobOut)
def get_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> JobOut:
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return job


@router.delete("/{job_id}", response_model=JobDeleteResponse)
def delete_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> JobDeleteResponse:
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
    token: str | None = Query(default=None, description="JWT for EventSource (browsers can't set headers)"),
) -> StreamingResponse:
    """Server-Sent Events stream of live job progress.

    Emits:
    - "ping" every 15s (keeps the connection alive)
    - "progress" when progress_pct changes
    - "event" for new log events
    - "done" / "error" when job finishes
    - "cancelled" if job gets cancelled

    Auth: prefer Authorization header; fall back to ?token= for EventSource.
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
    # 2. ?token= query param (EventSource)
    if not user and token:
        payload = decode_access_token(token)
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
                            "outputs": j.output_paths,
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


@router.get("/download/bulk")
def download_bulk_outputs(
    user: Annotated[dict, Depends(get_current_user)],
    ids: str = Query(..., description="Comma-separated job IDs (max 50)"),
) -> Response:
    """Bulk download multiple jobs as a single ZIP.

    Each job's outputs are stored under a folder named by the first 8 chars
    of the job_id. Only `done` jobs are included; non-done are skipped with
    a manifest file noting which IDs were excluded.
    """
    import io
    import zipfile
    from datetime import datetime

    job_ids = [jid.strip() for jid in ids.split(",") if jid.strip()]
    if not job_ids:
        raise HTTPException(status_code=400, detail="no job ids provided")
    if len(job_ids) > 50:
        raise HTTPException(status_code=400, detail="max 50 jobs per download")

    # Fetch all jobs (verify ownership)
    jobs = []
    skipped = []
    for jid in job_ids:
        job = job_service.get_job(jid, user_id=int(user["id"]))
        if not job:
            skipped.append({"id": jid, "reason": "not found or forbidden"})
            continue
        if job.status != "done":
            skipped.append({"id": jid, "reason": f"status is {job.status}, not done"})
            continue
        if not job.output_paths:
            skipped.append({"id": jid, "reason": "no output files"})
            continue
        jobs.append(job)

    if not jobs:
        raise HTTPException(status_code=404, detail="no valid jobs to download")

    # Build ZIP
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for job in jobs:
            folder = f"autosu-{job.id[:8]}-{job.input_filename.rsplit('.', 1)[0] if job.input_filename else 'job'}/"
            for p in job.output_paths:
                src = Path(p)
                if not src.exists():
                    continue
                # arcname = folder + filename
                zf.write(src, arcname=folder + src.name)

        # Add manifest
        manifest = {
            "generated_at": datetime.now().isoformat(),
            "total_jobs": len(jobs),
            "skipped": skipped,
            "jobs": [
                {
                    "id": j.id,
                    "filename": j.input_filename,
                    "size_bytes": j.total_output_bytes,
                    "completed_at": j.finished_at,
                }
                for j in jobs
            ],
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))

    buf.seek(0)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="autosu-bulk-{timestamp}.zip"',
            "X-Bulk-Count": str(len(jobs)),
            "X-Bulk-Skipped": str(len(skipped)),
        },
    )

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
        if not path.exists():
            raise HTTPException(status_code=410, detail="output file gone")
        return FileResponse(
            path=str(path),
            media_type="video/mp4",
            filename=path.name,
        )
    # Multiple files → zip on the fly
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in job.output_paths:
            src = Path(p)
            if not src.exists():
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
            if not path.exists():
                raise HTTPException(status_code=410, detail="output file gone")
            return FileResponse(
                path=str(path),
                media_type="video/mp4",
                filename=name,
            )
    raise HTTPException(status_code=404, detail="output not found")
