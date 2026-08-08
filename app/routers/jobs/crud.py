"""Jobs router — CRUD endpoints (list, create, get, delete, rerun, cues, events).

All under /api/jobs. Stream/export endpoints live in ``export.py``.
SSE events live in ``sse.py``.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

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
