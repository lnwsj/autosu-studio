"""Backward-compat shim — use ``app.core.normalize`` instead."""
from .normalize import (
    NormalizeSettings,
    VideoProbe,
    get_ffmpeg_path,
    get_ffprobe_path,
    load_normalize_settings,
    probe_video,
    run_normalize,
    save_normalize_settings,
)

__all__ = [
    "NormalizeSettings",
    "VideoProbe",
    "get_ffmpeg_path",
    "get_ffprobe_path",
    "load_normalize_settings",
    "probe_video",
    "run_normalize",
    "save_normalize_settings",
]
