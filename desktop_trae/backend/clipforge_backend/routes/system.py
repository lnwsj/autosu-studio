"""System routes — health, runtime info."""
from __future__ import annotations

from fastapi import APIRouter, Request

from ..core.probe import resolve_ffmpeg, resolve_ffprobe

router = APIRouter(prefix="", tags=["system"])


@router.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


@router.get("/runtime")
async def runtime(request: Request) -> dict:
    settings = request.app.state.settings
    ffmpeg = ""
    ffprobe = ""
    try:
        ffmpeg = resolve_ffmpeg(settings.ffmpeg_path)
    except FileNotFoundError:
        ffmpeg = ""
    try:
        ffprobe = resolve_ffprobe(settings.ffprobe_path, ffmpeg)
    except FileNotFoundError:
        ffprobe = ""
    return {
        "ffmpeg_path": ffmpeg,
        "ffmpeg_ok": bool(ffmpeg),
        "ffprobe_path": ffprobe,
        "whisper_model": settings.whisper_model,
        "data_dir": str(settings.data_dir),
        "version": "0.1.0",
    }
