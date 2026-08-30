"""FastAPI app factory for ClipForge backend."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import Settings, get_settings
from .core.jobs_store import JobsStore
from .core.runner import JobRunner
from .routes import exports, jobs, subtitles, system, ws

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = JobsStore()
        runner = JobRunner(store, settings)
        runner.start()
        app.state.store = store
        app.state.runner = runner
        app.state.settings = settings
        logger.info("ClipForge backend started on %s:%d", settings.host, settings.port)
        try:
            yield
        finally:
            await runner.stop()
            logger.info("ClipForge backend stopped")

    app = FastAPI(
        title="ClipForge Backend",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )

    origins = settings.cors_origins_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["http://127.0.0.1:55601"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(system.router)
    app.include_router(exports.router)
    app.include_router(subtitles.router)
    app.include_router(jobs.router)
    app.include_router(ws.router)

    return app
