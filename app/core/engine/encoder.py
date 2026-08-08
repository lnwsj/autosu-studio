"""AutoSu engine — ffmpeg encoder selection chain.

Picks the best encoder available on the host (NVENC > QSV > libx264)
and builds the encode args.

Public:
- _normalize_encoder_name
- _ffmpeg_supports_encoder
- _resolve_autosu_encoder_chain
- _build_video_encode_args
"""
from __future__ import annotations

import subprocess
from typing import Any

_ENCODER_SUPPORT_CACHE: dict[tuple[str, str], bool] = {}


def _normalize_encoder_name(value: Any) -> str:
    if not value:
        return ""
    return str(value).strip().lower()


def _ffmpeg_supports_encoder(ffmpeg_exe: str, encoder: str) -> bool:
    """Check if ffmpeg has the given encoder compiled in (libx264, h264_nvenc, ...)."""
    key = (ffmpeg_exe, encoder)
    if key in _ENCODER_SUPPORT_CACHE:
        return _ENCODER_SUPPORT_CACHE[key]
    try:
        out = subprocess.run(
            [ffmpeg_exe, "-hide_banner", "-encoders"],
            capture_output=True, text=True, timeout=10,
        )
        ok = f" {encoder} " in f" {out.stdout} " or f"\n{encoder} " in out.stdout
    except Exception:
        ok = False
    _ENCODER_SUPPORT_CACHE[key] = ok
    return ok


def _resolve_autosu_encoder_chain(ffmpeg_exe: str) -> tuple[str, list[str]]:
    """Return (initial_encoder, fallback_chain) for the host.

    Prefers NVENC if available, falls back to libx264.
    """
    if _ffmpeg_supports_encoder(ffmpeg_exe, "h264_nvenc"):
        return "h264_nvenc", ["h264_nvenc", "libx264"]
    if _ffmpeg_supports_encoder(ffmpeg_exe, "h264_qsv"):
        return "h264_qsv", ["h264_qsv", "libx264"]
    return "libx264", ["libx264"]


def _build_video_encode_args(encoder: str) -> list[str]:
    """Build the per-encoder ffmpeg args (excluding -c:v <encoder>)."""
    if encoder == "h264_nvenc":
        return ["-preset", "p4", "-rc", "vbr", "-cq", "23", "-b:v", "0"]
    if encoder == "h264_qsv":
        return ["-preset", "medium", "-global_quality", "23"]
    if encoder == "libx265":
        return ["-preset", "medium", "-crf", "23"]
    # Default: libx264
    return ["-preset", "medium", "-crf", "23"]
