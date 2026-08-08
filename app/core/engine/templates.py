"""AutoSu engine — subtitle template style + random template seed.

Public:
- _normalize_runner_template_id — validate template id
- _random_template_seed — pick a random template from the allowed list
- _subtitle_template_style — build the per-template style dict
"""
from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Any

from ..autosu_settings import (
    AUTOSU_FIXED_SUBTITLE_TEMPLATE_IDS,
    AUTOSU_RANDOM_TEMPLATE_ID,
    AUTOSU_SUBTITLE_TEMPLATE_IDS,
    AutoSuSettings,
)
from .karaoke import _is_karaoke_template
from .srt_ass import _to_ass_color


def _normalize_runner_template_id(value: Any) -> str:
    template_id = str(value or "default").strip().lower().replace("-", "_")
    return template_id if template_id in AUTOSU_SUBTITLE_TEMPLATE_IDS else "default"


def _random_template_seed(input_video: Path | None, settings: AutoSuSettings) -> tuple[int, str]:
    """Deterministically pick a random template based on filename + settings."""
    seed_src = str(input_video or "") + "|" + (settings.subtitle_template_id or "")
    digest = hashlib.md5(seed_src.encode("utf-8")).hexdigest()
    seed_int = int(digest[:8], 16)
    pool = sorted(AUTOSU_FIXED_SUBTITLE_TEMPLATE_IDS)
    pick = pool[seed_int % len(pool)]
    return seed_int, pick


# Pre-defined styles per template id
_TEMPLATE_STYLES: dict[str, dict[str, Any]] = {
    "default": {
        "font_size": 56, "font_color": "#ffffff", "border_color": "#000000",
        "background_color": "#000000", "background_opacity": 35,
        "position_percent": 85, "font_path": "",
        "outline_size": 2, "shadow_size": 1, "bold": False, "italic": False,
    },
    "yellow_pop": {
        "font_size": 64, "font_color": "#ffd23f", "border_color": "#000000",
        "background_color": "#000000", "background_opacity": 45,
        "position_percent": 80, "font_path": "",
        "outline_size": 3, "shadow_size": 2, "bold": True, "italic": False,
    },
    "white_clean": {
        "font_size": 52, "font_color": "#ffffff", "border_color": "#222222",
        "background_color": "#000000", "background_opacity": 25,
        "position_percent": 85, "font_path": "",
        "outline_size": 1, "shadow_size": 0, "bold": False, "italic": False,
    },
    "neon": {
        "font_size": 60, "font_color": "#00ffd2", "border_color": "#ff00d2",
        "background_color": "#000000", "background_opacity": 0,
        "position_percent": 80, "font_path": "",
        "outline_size": 4, "shadow_size": 4, "bold": True, "italic": False,
    },
    "boxed_classic": {
        "font_size": 54, "font_color": "#ffffff", "border_color": "#000000",
        "background_color": "#000000", "background_opacity": 80,
        "position_percent": 85, "font_path": "",
        "outline_size": 0, "shadow_size": 0, "bold": False, "italic": False,
    },
    "tiktok_big": {
        "font_size": 88, "font_color": "#ffffff", "border_color": "#000000",
        "background_color": "#000000", "background_opacity": 30,
        "position_percent": 75, "font_path": "",
        "outline_size": 5, "shadow_size": 2, "bold": True, "italic": False,
    },
    "caption_bold": {
        "font_size": 64, "font_color": "#ffffff", "border_color": "#000000",
        "background_color": "#ffd23f", "background_opacity": 90,
        "position_percent": 80, "font_path": "",
        "outline_size": 0, "shadow_size": 0, "bold": True, "italic": False,
    },
    "minimal": {
        "font_size": 48, "font_color": "#f0f0f0", "border_color": "#202020",
        "background_color": "#000000", "background_opacity": 0,
        "position_percent": 88, "font_path": "",
        "outline_size": 2, "shadow_size": 0, "bold": False, "italic": True,
    },
    "karaoke_highlight": {
        "font_size": 80, "font_color": "#ffffff", "border_color": "#000000",
        "background_color": "#000000", "background_opacity": 0,
        "position_percent": 15, "font_path": "",
        "outline_size": 3, "shadow_size": 1, "bold": True, "italic": False,
    },
}


def _subtitle_template_style(settings: AutoSuSettings, input_video: Path | None = None) -> dict[str, Any]:
    """Resolve the effective style for the current settings.

    Returns a dict of style fields. Per-job overrides take precedence
    over the template defaults.
    """
    base_template = _normalize_runner_template_id(
        getattr(settings, "subtitle_template_id", "default")
    )
    randomized = False
    random_seed = ""
    if base_template == AUTOSU_RANDOM_TEMPLATE_ID:
        seed_int, picked = _random_template_seed(input_video, settings)
        base_template = picked
        randomized = True
        random_seed = f"{seed_int:08x}"
    if base_template not in _TEMPLATE_STYLES:
        base_template = "default"
    style = dict(_TEMPLATE_STYLES[base_template])
    # Per-job overrides
    for k in style:
        v = getattr(settings, k, None)
        if v is not None:
            style[k] = v
    style["template_id"] = base_template
    style["randomized"] = randomized
    style["random_seed"] = random_seed
    return style
