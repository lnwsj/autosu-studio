"""Dashboard router — /api/dashboard/{stats, recent, admin}"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from ..deps import get_current_user, require_admin
from ..services import job_service

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/stats")
def my_stats(user: Annotated[dict, Depends(get_current_user)]) -> dict:
    """Per-user dashboard metrics."""
    return job_service.user_dashboard_stats(user_id=int(user["id"]))


@router.get("/recent")
def recent_jobs(
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = 10,
) -> dict:
    """Most recent jobs (any status)."""
    from ..db import get_connection
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, input_filename, status, mode, total_output_bytes, created_at "
        "FROM jobs WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
        (int(user["id"]), max(1, min(50, limit))),
    ).fetchall()
    jobs = []
    for row in rows:
        r = dict(row)
        jobs.append(
            {
                "id": str(r["id"]),
                "filename": str(r.get("input_filename", "")),
                "status": str(r["status"]),
                "mode": str(r.get("mode", "autosu_only")),
                "output_bytes": int(r.get("total_output_bytes", 0) or 0),
                "created_at": str(r.get("created_at", "")),
            }
        )
    return {"jobs": jobs}


@router.get("/admin")
def admin_stats(_: Annotated[dict, Depends(require_admin)]) -> dict:
    """Admin-only: global stats across all users."""
    return job_service.admin_dashboard_stats()


__all__ = ["router"]
