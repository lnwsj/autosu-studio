"""
Health router — /healthz, /version
"""
from __future__ import annotations

from datetime import datetime, timezone

import shutil
import subprocess
import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from .. import __version__
from ..config import settings
from ..db import get_connection
from ..services import job_service
from ..services.model_service import available_model_names, configured_model_ready


router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz() -> dict:
    db_ok = True
    db_error = ""
    try:
        conn = get_connection()
        conn.execute("SELECT 1").fetchone()
    except Exception:
        db_ok = False
        db_error = "database_unavailable"
    return {
        "ok": db_ok,
        "version": __version__,
        "db_ok": db_ok,
        "db_error": db_error,
        "ts": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/version")
def version() -> dict:
    return {"version": __version__, "name": "aisub-studio"}


@router.get("/readyz")
def readyz() -> JSONResponse:
    checks: dict[str, bool] = {}
    try:
        get_connection().execute("SELECT 1").fetchone()
        checks["database"] = True
    except Exception:
        checks["database"] = False
    ffmpeg = settings.ffmpeg_path or shutil.which("ffmpeg") or ""
    try:
        checks["ffmpeg"] = bool(ffmpeg) and subprocess.run(
            [ffmpeg, "-version"], capture_output=True, timeout=3, check=False
        ).returncode == 0
    except Exception:
        checks["ffmpeg"] = False
    if settings.worker_enabled:
        heartbeat = settings.db_path.parent / "worker_heartbeat.json"
        try:
            checks["worker"] = (time.time() - heartbeat.stat().st_mtime) < max(
                30.0, settings.worker_poll_interval * 5
            )
        except OSError:
            checks["worker"] = False
    else:
        checks["worker"] = True
    checks["model"] = configured_model_ready()
    ok = all(checks.values())
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"ok": ok, "version": __version__, "checks": checks},
    )


@router.get("/api/stats")
def public_stats() -> dict:
    """Public stats for the landing/marketing page (no auth required)."""
    return {
        "users_count": _safe_count(_count_users, default=0),
        "jobs_count": _safe_count(job_service.count_jobs, default=0),
        "version": __version__,
    }


@router.get("/api/config")
def public_config() -> dict:
    """Non-secret feature flags used by the code-native frontend."""
    return {
        "name": "AiSub Studio",
        "version": __version__,
        "guest_enabled": settings.guest_enabled,
        "gallery_enabled": settings.gallery_enabled,
        "webhooks_enabled": settings.webhooks_enabled,
        "realtime_enabled": settings.realtime_enabled,
        "spellfix_enabled": bool(settings.spellfix_enabled and settings.spellfix_api_key),
        "available_models": available_model_names(),
        "max_upload_bytes": settings.upload_max_bytes,
    }


def _safe_count(fn, default: int = 0) -> int:
    try:
        return int(fn())
    except Exception:
        return default


def _count_users() -> int:
    row = get_connection().execute("SELECT COUNT(*) AS c FROM users").fetchone()
    return int(row["c"]) if row else 0
