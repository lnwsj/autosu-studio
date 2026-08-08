"""AutoSu engine — SRT/ASS formatting helpers.

Public:
- _normalize_text
- _sec_to_srt / _sec_to_ass — time formatting
- _to_ass_color — hex → ASS color
- _ffmpeg_filter_path / _ffmpeg_escape_filter_value — ffmpeg escaping
- _ass_escape_text — ASS text escaping
- _ffmpeg_supports_encoder (moved to encoder.py)
"""
from __future__ import annotations

from pathlib import Path


def _normalize_text(value: Any) -> str:
    if value is None:
        return ""
    s = str(value)
    return s.strip()


def _sec_to_srt(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _sec_to_ass(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds - h * 3600 - m * 60
    return f"{h:d}:{m:02d}:{s:05.2f}"


def _to_ass_color(hex_value: str, alpha_percent: int = 0) -> str:
    """Convert #RRGGBB → ASS &HBBGGRR& (with optional alpha)."""
    if not hex_value:
        return "&H00000000"
    h = str(hex_value).lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return "&H00000000"
    try:
        r = int(h[0:2], 16)
        g = int(h[2:4], 16)
        b = int(h[4:6], 16)
    except ValueError:
        return "&H00000000"
    a = max(0, min(255, int(round(255 * (alpha_percent or 0) / 100.0))))
    return f"&H{a:02X}{b:02X}{g:02X}{r:02X}"


def _ffmpeg_filter_path(path: Path) -> str:
    """Escape a path for inclusion in an ffmpeg filter arg."""
    s = str(path).replace("\\", "/").replace(":", "\\:")
    return s


def _ffmpeg_escape_filter_value(text: str) -> str:
    """Escape a value for ffmpeg filter (subtitles=..., drawtext=...)."""
    if text is None:
        return ""
    s = str(text)
    # ffmpeg filter escaping: backslash, colon, single quote
    s = s.replace("\\", "\\\\")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def _ass_escape_text(text: str) -> str:
    """Escape text for ASS format (override tag stripping)."""
    if text is None:
        return ""
    s = str(text)
    # Strip newlines (ASS uses \N)
    s = s.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    return s
