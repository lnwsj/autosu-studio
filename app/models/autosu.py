"""AutoSu-specific Pydantic schemas (subtitle engine settings + runtime)."""
from __future__ import annotations

from pydantic import BaseModel, Field


class AutoSuSettings(BaseModel):
    """Full settings payload — what GET /api/autosu/settings returns."""
    enabled: bool = True
    model_name: str = "medium"
    subtitle_template_id: str = "default"
    language: str = "th"
    position: str = "bottom"
    position_percent: int = 88
    font_size: int = 42
    font_color: str = "#FFFFFF"
    border_color: str = "#000000"
    background_color: str = "#000000"
    background_opacity: int = 20
    font_path: str = ""
    max_words_per_line: int = 3
    max_syllables_per_line: int = 6
    speech_check_before_burn: bool = True
    ai_spellfix_before_burn: bool = True


class AutoSuSettingsUpdate(BaseModel):
    """PATCH-style update — only set fields are applied.

    Frontend uses PUT /api/autosu/settings with a partial payload; the
    service merges these onto the current saved settings.
    """
    enabled: bool | None = None
    model_name: str | None = None
    subtitle_template_id: str | None = None
    language: str | None = None
    position: str | None = None
    position_percent: int | None = Field(default=None, ge=0, le=100)
    font_size: int | None = Field(default=None, ge=8, le=320)
    font_color: str | None = None
    border_color: str | None = None
    background_color: str | None = None
    background_opacity: int | None = Field(default=None, ge=0, le=100)
    font_path: str | None = None
    max_words_per_line: int | None = Field(default=None, ge=1, le=40)
    max_syllables_per_line: int | None = Field(default=None, ge=1, le=40)
    speech_check_before_burn: bool | None = None
    ai_spellfix_before_burn: bool | None = None


class SubtitleTemplate(BaseModel):
    id: str
    name: str
    sample_class: str = ""
    description: str = ""


class AutoSuSettingsResponse(BaseModel):
    settings: AutoSuSettings
    templates: list[SubtitleTemplate] = Field(default_factory=list)
    config_path: str = ""


class AutoSuRuntime(BaseModel):
    ffmpeg_path: str = "ffmpeg"
    ffmpeg_ok: bool = False
    cuda_available: bool = False
    model_loaded: str = ""
    engine_version: str = ""


__all__ = [
    "AutoSuSettings",
    "AutoSuSettingsUpdate",
    "SubtitleTemplate",
    "AutoSuSettingsResponse",
    "AutoSuRuntime",
]
