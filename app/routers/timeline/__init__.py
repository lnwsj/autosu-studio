"""Timeline Studio router package.

Modules:
- ``_helpers`` — schema init, row mapping, path utilities
- ``logic``    — core business logic (process, reburn, SRT write)
- ``routes``   — FastAPI endpoints

Main app uses: ``app.include_router(timeline.routes.router)``
"""
from .routes import router

__all__ = ["router"]
