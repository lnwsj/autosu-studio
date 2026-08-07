"""
AutoSu service — settings load/save, template catalog, runtime info.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from ..config import APP_DIR, settings
from ..core.autosu_settings import (
    AUTOSU_SUBTITLE_TEMPLATE_CATALOG,
    AutoSuSettings,
    autosu_settings_path,
    autosu_subtitle_template_catalog,
    load_autosu_settings,
    save_autosu_settings,
)
from ..models.autosu import (
    AutoSuRuntime,
    AutoSuSettings as AutoSuSettingsModel,
    AutoSuSettingsResponse,
    AutoSuSettingsUpdate,
    SubtitleTemplate,
)


# ---------------------------------------------------------------------------
# Settings load/save (Pydantic ↔ dataclass)
# ---------------------------------------------------------------------------
def _to_model(d: AutoSuSettings) -> AutoSuSettingsModel:
    return AutoSuSettingsModel(
        enabled=bool(d.enabled),
        mode=str(getattr(d, "mode", "accuracy")),
        model_name=str(getattr(d, "model_name", "pathumma")),  # hidden via exclude=True
        subtitle_template_id=str(d.subtitle_template_id),
        language=str(d.language),
        position=str(d.position),
        position_percent=int(d.position_percent),
        font_size=int(d.font_size),
        font_color=str(d.font_color),
        border_color=str(d.border_color),
        background_color=str(d.background_color),
        background_opacity=int(d.background_opacity),
        font_path=str(d.font_path),
        max_words_per_line=int(d.max_words_per_line),
        max_syllables_per_line=int(d.max_syllables_per_line),
        speech_check_before_burn=bool(d.speech_check_before_burn),
        audio_polish=bool(getattr(d, "audio_polish", True)),
    )


def _to_dataclass(m: AutoSuSettingsModel | AutoSuSettingsUpdate, base: AutoSuSettings | None = None) -> dict:
    """Build a kwargs dict for AutoSuSettings (only non-None fields from update)."""
    if isinstance(m, AutoSuSettingsModel):
        return m.model_dump()
    # update: include only set fields
    data = m.model_dump(exclude_unset=True)
    if base is not None:
        # slots dataclasses don't expose __dict__; use to_dict() instead.
        merged = base.to_dict()
        merged.update(data)
        return merged
    return data


def get_settings() -> AutoSuSettingsResponse:
    d = load_autosu_settings()
    templates = [
        SubtitleTemplate(
            id=t["id"],
            name=t["name"],
            sample_class=t.get("sample_class", ""),
            description=t.get("description", ""),
        )
        for t in autosu_subtitle_template_catalog()
    ]
    return AutoSuSettingsResponse(
        settings=_to_model(d),
        templates=templates,
        config_path=str(autosu_settings_path()),
    )


def update_settings(payload: AutoSuSettingsUpdate) -> AutoSuSettingsModel:
    base = load_autosu_settings()
    merged = _to_dataclass(payload, base=base)
    # Build a new AutoSuSettings dataclass
    new = AutoSuSettings(**merged)
    save_autosu_settings(new)
    return _to_model(new)


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------
def list_templates() -> list[SubtitleTemplate]:
    return [
        SubtitleTemplate(
            id=t["id"],
            name=t["name"],
            sample_class=t.get("sample_class", ""),
            description=t.get("description", ""),
        )
        for t in autosu_subtitle_template_catalog()
    ]


# ---------------------------------------------------------------------------
# Runtime info
# ---------------------------------------------------------------------------
def _probe_ffmpeg() -> tuple[str, bool]:
    """Return (path, ok)."""
    from ..core.ffmpeg import get_ffmpeg_path

    try:
        path = get_ffmpeg_path()
    except Exception:
        path = "ffmpeg"
    try:
        result = subprocess.run(
            [path, "-version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        ok = result.returncode == 0
    except Exception:
        ok = False
    return path, ok


def _probe_cuda() -> bool:
    try:
        result = subprocess.run(
            ["nvidia-smi"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        return result.returncode == 0
    except Exception:
        return False


def get_runtime() -> AutoSuRuntime:
    from .. import __version__

    ffmpeg_path, ffmpeg_ok = _probe_ffmpeg()
    # Surface the user-facing engine mode, not the internal model name.
    current = load_autosu_settings()
    return AutoSuRuntime(
        ffmpeg_path=ffmpeg_path,
        ffmpeg_ok=ffmpeg_ok,
        cuda_available=_probe_cuda(),
        engine_mode=str(getattr(current, "mode", "accuracy")),
        engine_version=__version__,
    )


__all__ = [
    "get_settings",
    "update_settings",
    "list_templates",
    "get_runtime",
]
