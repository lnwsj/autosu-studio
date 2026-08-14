"""
AutoSu Studio — FastAPI application entry.

Run via:
    python main.py                # at repo root
or:
    uvicorn app.main:app --host 0.0.0.0 --port 55501
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import DATA_DIR, settings
from .db import init_schema
from .middleware import PlanMiddleware
from .routers import api_tokens as api_tokens_router
from .routers import auth as auth_router
from .routers import autosu as autosu_router
from .routers import batches as batches_router
from .routers import billing as billing_router
from .routers import sso as sso_router
from .routers import dashboard as dashboard_router
from .routers import gallery as gallery_router
from .routers import health as health_router
from .routers import jobs as jobs_router
from .routers import normalize as normalize_router
from .routers import preflight as preflight_router
from .routers import preview as preview_router
from .routers import ratelimit as ratelimit_router
from .routers import timeline as timeline_router
from .routers import uploads as uploads_router
from .routers import ws as ws_router
from .workers.job_worker import JobWorker, recover_stale_jobs


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=os.getenv("APP_LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("autosu")


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------
worker: JobWorker | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global worker
    # Startup
    logger.info("AutoSu Studio %s starting on port %d", __version__, settings.app_port)
    init_schema()
    # Recover stale jobs from previous crash
    try:
        recovered = recover_stale_jobs(stale_minutes=settings.stale_job_recovery_minutes)
        if recovered:
            logger.warning("Recovered %d stale jobs: %s", len(recovered), recovered[:5])
    except Exception as exc:
        logger.exception("Failed to recover stale jobs: %s", exc)
    # Start background worker
    worker = JobWorker(poll_interval=settings.worker_poll_interval)
    worker.start()
    logger.info("Background worker started")
    try:
        yield
    finally:
        # Shutdown
        logger.info("Shutting down — stopping worker...")
        if worker is not None:
            worker.stop()
            worker.join(timeout=10)
        logger.info("Worker stopped, goodbye.")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(
    title="AutoSu Studio",
    version=__version__,
    description="Membership + Subtitle (autosu_only) — minimal FastAPI app.",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# B2: Plan middleware — DISABLED due to SQLite lock contention in tests.
# Plan/feature info is fetched on-demand via:
# - get_current_user_plan() — FastAPI dependency (reuses auth user dict)
# - /api/billing/plan endpoint — returns plan + features for current user
# See app/routers/billing.py and app/services/feature_flags.py
# TODO: Re-enable middleware once we move to JWT-only plan claim (no DB)
# app.add_middleware(PlanMiddleware)


# ---------------------------------------------------------------------------
# Middleware — request id + frontend no-cache
# ---------------------------------------------------------------------------
@app.middleware("http")
async def request_id_echo(request: Request, call_next):
    rid = str(request.headers.get("X-Request-ID", "")).strip()
    response = await call_next(request)
    if rid:
        response.headers["X-Request-ID"] = rid
    return response


@app.middleware("http")
async def frontend_no_cache(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path in {"/", "/index.html", "/static/app.js", "/static/app.css"}:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# ---------------------------------------------------------------------------
# Error handler — uniform JSON shape
# ---------------------------------------------------------------------------
@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "internal_server_error", "message": str(exc)[:200]},
    )


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(health_router.router)
app.include_router(auth_router.router)
app.include_router(autosu_router.router)
app.include_router(uploads_router.router)
# jobs_router sub-routers: order matters! Static paths (export, download/bulk) must
# be registered BEFORE the {job_id} catch-all routes, otherwise /api/jobs/{job_id}
# matches first and the static routes get 404.
app.include_router(jobs_router.export.router)
app.include_router(jobs_router.cues.router)
app.include_router(jobs_router.crud.router)
app.include_router(jobs_router.sse.router)
app.include_router(api_tokens_router.router)
app.include_router(normalize_router.router)
app.include_router(dashboard_router.router)
app.include_router(ws_router.router)
app.include_router(gallery_router.router)
app.include_router(preview_router.router)
app.include_router(preflight_router.router)
app.include_router(batches_router.router)
app.include_router(ratelimit_router.router)
app.include_router(timeline_router.router)
app.include_router(billing_router.router)
app.include_router(sso_router.router)


# ---------------------------------------------------------------------------
# Static frontend
# ---------------------------------------------------------------------------
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@app.get("/", include_in_schema=False)
def root_index() -> FileResponse:
    index_html = STATIC_DIR / "index.html"
    if not index_html.exists():
        return FileResponse(  # tiny placeholder if frontend not built yet
            content=b"<!doctype html><h1>AutoSu Studio</h1><p>Frontend not built yet.</p>",
            media_type="text/html",
        )
    return FileResponse(str(index_html))


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Preview static — generated template preview MP4s (cached forever)
PREVIEW_DIR = DATA_DIR / "preview"
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/preview", StaticFiles(directory=str(PREVIEW_DIR)), name="preview")
