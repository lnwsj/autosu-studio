"""Normalize video engine package — ffmpeg-based pipeline for cleaning videos.

Pipeline:
  1. (Optional) Trim cut at start/end
  2. (Optional) Audio loudness normalize (EBU R128, 2-pass)
  3. (Optional) Audio resample + channel mix
  4. (Optional) Color: auto or manual
  5. (Optional) Video scale (resolution + aspect)
  6. (Optional) Video FPS
  7. Encode with libx264 / h264_nvenc / libx265

Modules:
- ``settings``  — NormalizeSettings dataclass + load/save
- ``probe``     — VideoProbe + probe_video (ffprobe wrapper)
- ``filters``   — ffmpeg filter chain builders + loudnorm pass1
- ``pipeline``  — main run_normalize() function

Public API re-exported at package level.
"""
from .settings import NormalizeSettings, load_normalize_settings, save_normalize_settings
from .probe import VideoProbe, probe_video, get_ffmpeg_path, get_ffprobe_path
from .pipeline import run_normalize

__all__ = [
    "NormalizeSettings",
    "load_normalize_settings",
    "save_normalize_settings",
    "VideoProbe",
    "probe_video",
    "get_ffmpeg_path",
    "get_ffprobe_path",
    "run_normalize",
]
