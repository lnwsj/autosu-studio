"""Batches router — group jobs for bulk operations.

Endpoints:
  POST   /api/batches                 — create new batch
  GET    /api/batches                 — list user's batches
  GET    /api/batches/{batch_id}      — get batch details + jobs
  DELETE /api/batches/{batch_id}      — delete batch (jobs not deleted)
  GET    /api/batches/{batch_id}/download — download all done jobs as ZIP
"""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from ..deps import get_current_user
from ..services import batch_service, job_service

router = APIRouter(prefix="/api/batches", tags=["batches"])


@router.post("")
async def create_batch(
    user: Annotated[dict, Depends(get_current_user)],
    name: str = "",
    settings: dict = {},
):
    """Create a new batch (group container for multiple jobs)."""
    batch_id = batch_service.create_batch(
        user_id=int(user["id"]),
        name=name,
        settings=settings,
    )
    return {"batch_id": batch_id, "name": name}


@router.get("")
async def list_batches(
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """List user's batches (newest first)."""
    batches, total = batch_service.list_batches(
        user_id=int(user["id"]), limit=limit, offset=offset
    )
    return {
        "batches": batches,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{batch_id}")
async def get_batch(
    batch_id: str,
    user: Annotated[dict, Depends(get_current_user)],
):
    """Get batch details + list of jobs in this batch."""
    batch = batch_service.get_batch(batch_id, user_id=int(user["id"]))
    if not batch:
        raise HTTPException(status_code=404, detail="batch not found")

    # Get jobs in this batch
    jobs, _ = job_service.list_jobs(
        user_id=int(user["id"]),
        limit=100,
        offset=0,
        status_filter="*",
        search="",
    )
    # Filter to just this batch (jobs are JobOut models, convert to dict)
    jobs = [
        j.model_dump() if hasattr(j, "model_dump") else dict(j)
        for j in jobs
        if j.batch_id == batch_id
    ]

    return {
        "batch": batch,
        "jobs": jobs,
    }


@router.delete("/{batch_id}")
async def delete_batch(
    batch_id: str,
    user: Annotated[dict, Depends(get_current_user)],
):
    """Delete batch (jobs themselves are NOT deleted, just unlinked)."""
    ok = batch_service.delete_batch(batch_id, user_id=int(user["id"]))
    if not ok:
        raise HTTPException(status_code=404, detail="batch not found")
    return {"status": "deleted", "batch_id": batch_id}


@router.get("/{batch_id}/download")
async def download_batch(
    batch_id: str,
    user: Annotated[dict, Depends(get_current_user)],
):
    """Download all done jobs in this batch as a single ZIP.

    Reuses the same ZIP format as /api/jobs/download/bulk but pre-resolves
    the job IDs from the batch.
    """
    batch = batch_service.get_batch(batch_id, user_id=int(user["id"]))
    if not batch:
        raise HTTPException(status_code=404, detail="batch not found")

    # Get all jobs in batch
    all_jobs, _ = job_service.list_jobs(
        user_id=int(user["id"]), limit=200, offset=0, status_filter="*", search=""
    )
    # Convert JobOut to dict for consistent dict-like access
    jobs = [
        j.model_dump() if hasattr(j, "model_dump") else dict(j)
        for j in all_jobs
        if j.batch_id == batch_id
    ]

    if not jobs:
        raise HTTPException(status_code=404, detail="no jobs in batch")

    # Build ZIP (same as bulk)
    done_jobs = [j for j in jobs if j.get("status") == "done"]
    if not done_jobs:
        raise HTTPException(
            status_code=409,
            detail=f"no done jobs in batch (have {len(jobs)} jobs total)",
        )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for job in done_jobs:
            folder = f"autosu-{job['id'][:8]}-{(job.get('input_filename') or 'job').rsplit('.', 1)[0]}/"
            for p in job.get("output_paths") or []:
                src = Path(p)
                if not src.exists():
                    continue
                zf.write(src, arcname=folder + src.name)

        # Manifest
        manifest = {
            "batch_id": batch_id,
            "batch_name": batch.get("name", ""),
            "generated_at": datetime.now().isoformat(),
            "total_jobs_in_batch": len(jobs),
            "done_jobs": len(done_jobs),
            "jobs": [
                {
                    "id": j["id"],
                    "filename": j.get("input_filename"),
                    "status": j.get("status"),
                    "size_bytes": j.get("total_output_bytes"),
                }
                for j in jobs
            ],
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))

    buf.seek(0)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_name = (batch.get("name") or "batch").replace("/", "_")[:32]
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="autosu-{safe_name}-{timestamp}.zip"',
            "X-Batch-Count": str(len(done_jobs)),
        },
    )
