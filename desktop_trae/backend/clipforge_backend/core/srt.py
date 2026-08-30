"""SRT/VTT subtitle serializers."""
from __future__ import annotations

from typing import Iterable


def _fmt_ts(seconds: float, sep: str) -> str:
    if seconds < 0:
        seconds = 0.0
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds - (h * 3600) - (m * 60)
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", sep)


def cues_to_srt(cues: Iterable[dict]) -> str:
    lines: list[str] = []
    for i, cue in enumerate(cues, 1):
        start = float(cue.get("start", 0.0))
        end = float(cue.get("end", 0.0))
        text = str(cue.get("text", "")).strip()
        lines.append(str(i))
        lines.append(f"{_fmt_ts(start, ',')} --> {_fmt_ts(end, ',')}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines)


def cues_to_vtt(cues: Iterable[dict]) -> str:
    lines = ["WEBVTT", ""]
    for i, cue in enumerate(cues, 1):
        start = float(cue.get("start", 0.0))
        end = float(cue.get("end", 0.0))
        text = str(cue.get("text", "")).strip()
        lines.append(str(i))
        lines.append(f"{_fmt_ts(start, '.')} --> {_fmt_ts(end, '.')}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines)
