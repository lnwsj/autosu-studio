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
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import DATA_DIR, settings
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
from .routers import webhooks as webhooks_router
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
    if settings.worker_enabled:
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
    else:
        worker = None
        logger.info("Background worker disabled")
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
    title="AiSub Studio",
    version=__version__,
    description="Membership + Subtitle (autosu_only) — minimal FastAPI app.",
    lifespan=lifespan,
    docs_url=None if settings.app_env.lower() in {"prod", "production"} else "/api/docs",
    redoc_url=None if settings.app_env.lower() in {"prod", "production"} else "/api/redoc",
    openapi_url=None if settings.app_env.lower() in {"prod", "production"} else "/api/openapi.json",
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=settings.cors_origins_list != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts_list)


# ---------------------------------------------------------------------------
# Middleware — request id + frontend no-cache
# ---------------------------------------------------------------------------
@app.middleware("http")
async def request_id_echo(request: Request, call_next):
    rid = str(request.headers.get("X-Request-ID", "")).strip() or str(uuid.uuid4())
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", rid):
        rid = str(uuid.uuid4())
    request.state.request_id = rid
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    return response


_rate_lock = threading.Lock()
_rate_events: dict[tuple[str, str], deque[float]] = defaultdict(deque)
# Track the last time we garbage-collected _rate_events. Bounded GC so the
# dict does not grow without limit when many clients hit the API.
_rate_last_gc: float = 0.0
_RATE_GC_INTERVAL_SEC = 300.0  # every 5 minutes
_RATE_KEY_TTL_SEC = 600.0     # drop keys idle for >10 min


def _rate_limit_for(path: str) -> tuple[str, int] | None:
    if path.startswith("/api/auth/"):
        return ("auth", settings.auth_rate_limit_per_minute)
    if path.startswith(("/api/uploads", "/api/jobs", "/api/normalize")):
        return ("work", settings.api_rate_limit_per_minute)
    return None


def _rate_gc(now: float) -> None:
    """Drop idle client buckets. Bounded GC prevents dict growth."""
    global _rate_last_gc
    if now - _rate_last_gc < _RATE_GC_INTERVAL_SEC:
        return
    _rate_last_gc = now
    cutoff = now - _RATE_KEY_TTL_SEC
    stale = [k for k, ev in _rate_events.items() if not ev or ev[-1] < cutoff]
    for k in stale:
        _rate_events.pop(k, None)


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    rule = _rate_limit_for(request.url.path)
    if rule is not None:
        bucket, limit = rule
        client = request.client.host if request.client else "unknown"
        key = (bucket, client)
        now = time.monotonic()
        with _rate_lock:
            _rate_gc(now)
            events = _rate_events[key]
            while events and events[0] <= now - 60.0:
                events.popleft()
            if len(events) >= limit:
                rid = str(request.headers.get("X-Request-ID", ""))
                if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", rid):
                    rid = str(uuid.uuid4())
                return JSONResponse(
                    status_code=429,
                    content={"detail": "rate_limit_exceeded"},
                    headers={"Retry-After": "60", "X-Request-ID": rid},
                )
            events.append(now)
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    )
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; base-uri 'self'; frame-ancestors 'none'; "
        "object-src 'none'; form-action 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
        "font-src 'self' data:; media-src 'self' blob:; "
        "connect-src 'self' ws: wss:",
    )
    forwarded_proto = request.headers.get("x-forwarded-proto", "").lower()
    if request.url.scheme == "https" or forwarded_proto == "https":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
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
    rid = str(getattr(request.state, "request_id", "") or uuid.uuid4())
    return JSONResponse(
        status_code=500,
        content={"detail": "internal_server_error", "message": "An unexpected server error occurred."},
        headers={"X-Request-ID": rid},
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
app.include_router(webhooks_router.router)
app.include_router(normalize_router.router)
app.include_router(dashboard_router.router)
if settings.realtime_enabled:
    app.include_router(ws_router.router)
app.include_router(gallery_router.router)
app.include_router(preview_router.router)
app.include_router(preflight_router.router)


# ---------------------------------------------------------------------------
# Static frontend
# ---------------------------------------------------------------------------
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@app.get("/", include_in_schema=False)
def root_index():
    index_html = STATIC_DIR / "index.html"
    if not index_html.exists():
        return HTMLResponse(  # tiny placeholder if frontend not built yet
            content="<!doctype html><h1>AiSub Studio</h1><p>Frontend not built yet.</p>",
            media_type="text/html",
        )
    return FileResponse(str(index_html))


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Preview static — generated template preview MP4s (cached forever)
PREVIEW_DIR = DATA_DIR / "preview"
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/preview", StaticFiles(directory=str(PREVIEW_DIR)), name="preview")
