"""
Health router — /healthz, /version
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter

from .. import __version__
from ..db import get_connection
from ..services import job_service


router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz() -> dict:
    db_ok = True
    db_error = ""
    try:
        conn = get_connection()
        conn.execute("SELECT 1").fetchone()
    except Exception as e:
        db_ok = False
        db_error = str(e)
    return {
        "ok": db_ok,
        "version": __version__,
        "db_ok": db_ok,
        "db_error": db_error,
        "ts": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/version")
def version() -> dict:
    return {"version": __version__, "name": "autosu-studio"}


@router.get("/api/stats")
def public_stats() -> dict:
    """Public stats for the landing/marketing page (no auth required)."""
    return {
        "users_count": _safe_count(job_service.count_jobs, default=0),
        "jobs_count": 0,  # hide for now
        "version": __version__,
    }


def _safe_count(fn, default: int = 0) -> int:
    try:
        return int(fn())
    except Exception:
        return default
