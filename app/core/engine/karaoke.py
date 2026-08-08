"""AutoSu engine — karaoke highlight helpers.

Public:
- _AUTOSU_ASS_RAW_PREFIX — sentinel for ASS-raw text
- _is_karaoke_template — check if a template is karaoke mode
- _ass_raw_text / _is_ass_raw_text / _strip_ass_raw_prefix
- _karaoke_duration_cs — duration in centiseconds
- _karaoke_ass_text — render karaoke text with \\kf tags
"""
from __future__ import annotations

from ..autosu_settings import AUTOSU_RANDOM_TEMPLATE_ID, AutoSuSettings
from .srt_ass import _ass_escape_text

_AUTOSU_ASS_RAW_PREFIX = "__AUTOSU_ASS_RAW__:"


def _is_karaoke_template(settings: AutoSuSettings) -> bool:
    template_id = str(getattr(settings, "subtitle_template_id", "") or "").strip().lower().replace("-", "_")
    return template_id in {"karaoke_highlight", AUTOSU_RANDOM_TEMPLATE_ID}


def _ass_raw_text(value: str) -> str:
    return f"{_AUTOSU_ASS_RAW_PREFIX}{value}"


def _is_ass_raw_text(value: str) -> bool:
    return str(value or "").startswith(_AUTOSU_ASS_RAW_PREFIX)


def _strip_ass_raw_prefix(value: str) -> str:
    return str(value or "")[len(_AUTOSU_ASS_RAW_PREFIX) :]


def _karaoke_duration_cs(start: float, end: float, fallback_cs: int = 20) -> int:
    try:
        duration_cs = int(round(max(0.01, float(end) - float(start)) * 100.0))
    except Exception:
        duration_cs = fallback_cs
    return max(1, min(600, duration_cs))


def _karaoke_ass_text(parts: list[tuple[float, float, str]], separator: str = "") -> str:
    """Render karaoke text with \\kf tags for word-by-word highlighting."""
    rendered: list[str] = []
    for idx, (start, end, raw_text) in enumerate(parts):
        text = _ass_escape_text(raw_text)
        if not text:
            continue
        if idx > 0 and separator:
            rendered.append(separator)
        rendered.append(r"{\kf" + str(_karaoke_duration_cs(start, end)) + "}" + text)
    return "".join(rendered)
