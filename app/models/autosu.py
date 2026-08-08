"""AutoSu-related Pydantic models (settings + templates)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Subtitle templates
# ---------------------------------------------------------------------------
class SubtitleTemplate(BaseModel):
    id: str
    name: str
    sample_class: str
    description: str


# ---------------------------------------------------------------------------
# AutoSu settings (mirrors the dataclass in app.core.autosu_settings)
# ---------------------------------------------------------------------------
class AutoSuSettings(BaseModel):
    enabled: bool = True
    model_name: Literal["tiny", "base", "small", "medium", "large", "pathumma"] = "pathumma"
    subtitle_template_id: str = "yellow_pop"
    language: str = "th"  # th, en, zh, ja, auto
    position: Literal["top", "bottom", "middle"] = "top"
    position_percent: int = Field(default=28, ge=0, le=100)
    font_size: int = Field(default=220, ge=20, le=500)
    font_color: str = "#FFE84D"
    border_color: str = "#111111"
    background_color: str = "#000000"
    background_opacity: int = Field(default=10, ge=0, le=100)
    font_path: str = "/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf"
    max_words_per_line: int = Field(default=3, ge=1, le=10)
    max_syllables_per_line: int = Field(default=1, ge=1, le=10)
    speech_check_before_burn: bool = True
    ai_spellfix_before_burn: bool = True


class AutoSuSettingsUpdate(BaseModel):
    """Partial update — only provided fields are written."""

    enabled: bool | None = None
    model_name: Literal["tiny", "base", "small", "medium", "large", "pathumma"] | None = None
    subtitle_template_id: str | None = None
    language: str | None = None
    position: Literal["top", "bottom", "middle"] | None = None
    position_percent: int | None = Field(default=None, ge=0, le=100)
    font_size: int | None = Field(default=None, ge=20, le=500)
    font_color: str | None = None
    border_color: str | None = None
    background_color: str | None = None
    background_opacity: int | None = Field(default=None, ge=0, le=100)
    font_path: str | None = None
    max_words_per_line: int | None = Field(default=None, ge=1, le=10)
    max_syllables_per_line: int | None = Field(default=None, ge=1, le=10)
    speech_check_before_burn: bool | None = None
    ai_spellfix_before_burn: bool | None = None


class AutoSuSettingsResponse(BaseModel):
    settings: AutoSuSettings
    templates: list[SubtitleTemplate]
    config_path: str


class AutoSuRuntime(BaseModel):
    ffmpeg_path: str
    ffmpeg_ok: bool
    cuda_available: bool
    model_loaded: str
    engine_version: str
