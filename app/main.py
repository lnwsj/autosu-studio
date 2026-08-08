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
from .config import DATA_DIR, get_bundle_dir, settings
from .db import init_schema
from .routers import api_tokens as api_tokens_router
from .routers import auth as auth_router
from .routers import autosu as autosu_router
from .routers import dashboard as dashboard_router
from .routers import gallery as gallery_router
from .routers import health as health_router
from .routers import jobs as jobs_router
from .routers import normalize as normalize_router
from .routers import preflight as preflight_router
from .routers import preview as preview_router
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

    # SECURITY (2026-08-08): refuse to start with a known-default auth_secret
    # unless the operator explicitly opted in via APP_AUTH_ALLOW_INSECURE_DEFAULT=1.
    # This blocks the "shipped dist_exe" attack where a copied folder shares
    # its JWT signing key with every other copy.
    if (
        settings.auth_required
        and settings.auth_refuse_insecure_default
        and settings.auth_secret_is_known_insecure
        and os.getenv("APP_AUTH_ALLOW_INSECURE_DEFAULT", "").strip().lower()
        not in {"1", "true", "yes", "on"}
    ):
        raise RuntimeError(
            "🛑 Refusing to start: APP_AUTH_SECRET is still set to a shipped default. "
            "Generate one with `python -c \"from app.config import "
            "generate_random_secret; print(generate_random_secret())\"` and set it "
            "in your .env file (APP_AUTH_SECRET=...). To override this check for "
            "a single boot, set APP_AUTH_ALLOW_INSECURE_DEFAULT=1."
        )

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
app.include_router(jobs_router.router)
app.include_router(api_tokens_router.router)
app.include_router(normalize_router.router)
app.include_router(dashboard_router.router)
app.include_router(ws_router.router)
app.include_router(gallery_router.router)
app.include_router(preview_router.router)
app.include_router(preflight_router.router)


# ---------------------------------------------------------------------------
# Static frontend
# ---------------------------------------------------------------------------
# When running frozen (PyInstaller onefile), static/ is inside the bundle.
STATIC_DIR = get_bundle_dir() / "static"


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

# Preview static — generated template preview MP4s (cached forever).
# SECURITY (2026-08-08): serve DATA_DIR/preview (NOT DATA_DIR root) so users
# can't browse `uploads/` or `outputs/` via /preview/... paths. The
# normalize_preview dir is served via a dedicated route below (registered
# BEFORE the mount so the mount doesn't shadow it).
PREVIEW_DIR = DATA_DIR / "preview"
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
NORM_PREVIEW_DIR = DATA_DIR / "normalize_preview"
NORM_PREVIEW_DIR.mkdir(parents=True, exist_ok=True)


@app.get("/preview/normalize_preview/{filename}", include_in_schema=False)
def _serve_normalize_preview(filename: str):
    """Serve a user-rendered normalize preview. Path is sandboxed to
    NORM_PREVIEW_DIR and filename must match the UUID we generate."""
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    import re as _re
    if not _re.fullmatch(r"[a-f0-9]{32}\.mp4", filename):
        raise HTTPException(status_code=400, detail="invalid preview filename")
    norm_root = NORM_PREVIEW_DIR.resolve()
    target = (norm_root / filename).resolve()
    if norm_root != target and norm_root not in target.parents:
        raise HTTPException(status_code=400, detail="path traversal")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="preview not found")
    return FileResponse(str(target), media_type="video/mp4")


app.mount("/preview", StaticFiles(directory=str(PREVIEW_DIR)), name="preview")
