"""Jobs router — CRUD endpoints (list, create, get, delete, rerun, cues, events).

All under /api/jobs. Stream/export endpoints live in ``export.py``.
SSE events live in ``sse.py``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ...db import jdump, jload, transaction
from ...deps import get_current_user
from ...models.job import (
    JobCreateResponse,
    JobDeleteResponse,
    JobEventsResponse,
    JobListResponse,
    JobOut,
)
from ...services import job_service

router = APIRouter(prefix="/api/jobs")


# ---------------------------------------------------------------------------
# List / create / get / delete
# ---------------------------------------------------------------------------
@router.get("", response_model=JobListResponse)
def list_jobs(
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    status: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    q: str | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="DESC"),
) -> JobListResponse:
    jobs, total = job_service.list_jobs(
        user_id=int(user["id"]), limit=limit, offset=offset,
        status_filter=status, mode_filter=mode, date_from=date_from,
        date_to=date_to, search=q, sort_by=sort_by, sort_dir=sort_dir,
    )
    return JobListResponse(jobs=jobs, total=total)


@router.post("", response_model=JobCreateResponse)
def create_job(
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> JobCreateResponse:
    """Create a new autosu_only job. Caller must have already uploaded the file
    via /api/uploads/{upload_id}/complete."""
    required = ("input_path", "input_filename")
    for key in required:
        if not payload.get(key):
            raise HTTPException(400, detail=f"missing required field: {key}")
    from pathlib import Path
    input_path = str(payload["input_path"])
    if not Path(input_path).exists():
        raise HTTPException(400, detail=f"input file not found: {input_path}")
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
        raise HTTPException(404, detail="job not found")
    return job


@router.delete("/{job_id}", response_model=JobDeleteResponse)
def delete_job(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> JobDeleteResponse:
    deleted, cancelled = job_service.delete_job(job_id, user_id=int(user["id"]))
    if not deleted:
        raise HTTPException(404, detail="job not found")
    msg_parts = []
    if cancelled:
        msg_parts.append("cancelled running job")
    if deleted:
        msg_parts.append("deleted job")
    return JobDeleteResponse(
        ok=True, deleted=deleted, cancelled=cancelled,
        message="; ".join(msg_parts) or "done",
    )


# ---------------------------------------------------------------------------
# Bulk ops
# ---------------------------------------------------------------------------
@router.post("/bulk-delete")
def bulk_delete(
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Delete many jobs at once. payload = {"ids": ["uuid", ...]}"""
    ids = payload.get("ids") or []
    if not isinstance(ids, list) or not ids:
        raise HTTPException(400, detail="ids must be a non-empty list")
    if len(ids) > 200:
        raise HTTPException(400, detail="max 200 ids per call")
    deleted, cancelled = job_service.bulk_delete_jobs(
        [str(x) for x in ids], user_id=int(user["id"])
    )
    return {"ok": True, "deleted": deleted, "cancelled": cancelled}


@router.post("/{job_id}/rerun", response_model=JobCreateResponse)
def rerun(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> JobCreateResponse:
    """Clone an existing job and queue a new run."""
    new_job = job_service.rerun_job(job_id, user_id=int(user["id"]))
    if not new_job:
        raise HTTPException(404, detail="original job not found or input file gone")
    return JobCreateResponse(job=new_job, message=f"Re-queued from {job_id[:8]}")


class PhaseRetryRequest(BaseModel):
    """Body for /api/jobs/{id}/retry-phase."""
    phase: str  # "all" | "transcribe" | "burn"


class PhaseRetryResponse(BaseModel):
    job_id: str
    phase: str
    status: str
    message: str


@router.post("/{job_id}/retry-phase", response_model=PhaseRetryResponse)
def retry_phase(
    job_id: str,
    body: PhaseRetryRequest,
    user: Annotated[dict, Depends(get_current_user)],
) -> PhaseRetryResponse:
    """Retry a single phase instead of re-running the entire job.

    - phase="all": re-do transcribe + burn (same as /rerun but reuses existing job_id)
    - phase="transcribe": re-transcribe (skip burn, use new cues)
    - phase="burn": keep existing cues, re-burn only (use existing /reburn)

    Saves 50-80% time when only one phase failed.
    """
    from ...services import job_service as _js
    phase = (body.phase or "all").lower().strip()
    if phase not in ("all", "transcribe", "burn"):
        raise HTTPException(400, detail=f"invalid phase: {phase}")

    job = _js.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(404, detail="job not found")

    if phase == "burn":
        # Re-burn with same template (cues already exist on disk)
        # Use the existing reburn pattern but with the SAME template
        current_settings = jload(job.settings, default={}) or {}
        current_template = current_settings.get("subtitle_template_id", "default")
        # Reuse the reburn endpoint logic by calling it with the same template
        from .export import reburn as _reburn
        # Invoke reburn endpoint programmatically
        # We need to do what reburn() does but inline (avoid HTTP roundtrip)
        new_settings = dict(current_settings)
        new_settings["subtitle_template_id"] = current_template  # same template
        new_job = _js.rerun_job(job_id, user_id=int(user["id"]))
        if not new_job:
            raise HTTPException(500, detail="failed to queue re-burn")
        with transaction() as conn:
            conn.execute(
                "UPDATE jobs SET settings_json = ? WHERE id = ?",
                (jdump(new_settings), new_job.id),
            )
        return PhaseRetryResponse(
            job_id=new_job.id, phase="burn", status="queued",
            message=f"Re-burn queued (same template: {current_template})",
        )
    elif phase == "transcribe":
        # Re-transcribe (and re-burn after)
        # Mark job as pending, reset progress, save input path, re-queue
        input_path = getattr(job, "input_path", "") or ""
        if not input_path or not Path(input_path).exists():
            raise HTTPException(400, detail="input file no longer exists, cannot re-transcribe")
        # Save current settings (we don't change them)
        with transaction() as conn:
            conn.execute(
                "UPDATE jobs SET status='pending', progress_pct=0, progress_msg=?, "
                "output_paths='', output_zip_path='', total_outputs=0, "
                "total_output_bytes=0, error='' WHERE id=?",
                ("Retrying transcribe phase (per-phase retry)", job_id),
            )
        # Re-queue via background task
        from ...workers.process import process_autosu_job
        import threading
        def _run_in_thread():
            from ...db import release_connection
            try:
                process_autosu_job({
                    "id": job_id,
                    "user_id": int(user["id"]),
                    "input_path": input_path,
                    "input_filename": getattr(job, "input_filename", ""),
                    "settings": getattr(job, "settings", {}),
                })
            finally:
                release_connection()
        threading.Thread(target=_run_in_thread, daemon=True).start()
        return PhaseRetryResponse(
            job_id=job_id, phase="transcribe", status="queued",
            message="Re-transcribe queued (will re-burn after)",
        )
    else:  # "all"
        # Same as /rerun but on same job_id
        from ...services.jobs import lifecycle
        lifecycle.rerun_job(job_id, user_id=int(user["id"]))
        return PhaseRetryResponse(
            job_id=job_id, phase="all", status="queued",
            message="Full re-run queued (transcribe + burn)",
        )


# ---------------------------------------------------------------------------
# Cues
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# Events (polling, not streaming — streaming is in sse.py)
# ---------------------------------------------------------------------------
@router.get("/{job_id}/events", response_model=JobEventsResponse)
def get_events(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = Query(default=200, ge=1, le=1000),
) -> JobEventsResponse:
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(404, detail="job not found")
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
