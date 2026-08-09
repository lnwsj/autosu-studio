"""Jobs router package — split from original 607 LoC flat file.

Modules:
- ``crud``   — list, create, get, delete, rerun, bulk-delete, events
- ``cues``   — subtitle cues editor (in-browser edit + re-burn)
- ``export`` — CSV/SRT/VTT export, reburn, downloads
- ``sse``    — Server-Sent Events live progress stream

All sub-routers are mounted under the same /api/jobs prefix.
"""
from fastapi import APIRouter

from . import crud, cues, export, sse

router = APIRouter()
# routes are mounted directly in main.py



__all__ = ["router"]
