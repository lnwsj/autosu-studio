"""Normalize video settings — dataclass + load/save to JSON.

Used by the Normalize engine (ffmpeg pipeline) to clean/standardize videos
before they hit the subtitle pipeline. Helps Whisper transcribe more accurately
by:
  - Resampling audio to a known rate
  - Normalizing loudness to broadcast standard (EBU R128)
  - Down-scaling resolution so we don't process 4K unnecessarily
  - Stabilizing FPS
  - Trimming dead air
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def _env_flag(name: str, default: str = "0") -> bool:
    import os
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


@dataclass
class NormalizeSettings:
    """User-tunable normalization options.

    All fields are optional. ``None`` = keep original.
    """

    # ---- Video ----
    target_resolution: str | None = None      # "480p" | "720p" | "1080p" | "4k" | None
    target_fps: int | None = None            # 24 | 25 | 30 | 60 | None
    target_aspect: str | None = None         # "16:9" | "9:16" | "1:1" | "4:3" | None
    video_codec: str = "libx264"             # libx264 | h264_nvenc | libx265
    video_crf: int = 18                      # 0-51 (lower = better)
    video_preset: str = "fast"               # ultrafast, fast, medium, slow

    # ---- Audio ----
    audio_lufs: float | None = -16.0         # EBU R128 target loudness; None = no normalize
    audio_sample_rate: int | None = 48000    # 16000 | 22050 | 44100 | 48000 | None
    audio_channels: int | None = 2          # 1 (mono) | 2 (stereo) | None
    audio_bitrate: str = "192k"              # AAC bitrate

    # ---- Color (optional) ----
    auto_color: bool = False                 # Use auto-contrasting filter
    brightness: float = 0.0                  # -1.0 to 1.0
    contrast: float = 1.0                    # 0.5 to 2.0
    saturation: float = 1.0                  # 0.0 to 2.0

    # ---- Trim (optional) ----
    trim_start_sec: float = 0.0
    trim_end_sec: float | None = None        # None = to end

    # ---- Silence removal (optional) ----
    remove_silence: bool = False             # Auto-remove silent gaps
    silence_threshold_db: float = -30.0      # Audio below this dB counts as silence
    silence_min_duration_sec: float = 0.5    # Min silence length to cut (sec)
    silence_padding_sec: float = 0.05        # Keep tiny padding on each side (avoid abrupt cuts)

    def is_noop(self) -> bool:
        """Return True if settings would not change the input."""
        return (
            self.target_resolution is None
            and self.target_fps is None
            and self.target_aspect is None
            and self.video_codec == "libx264"
            and self.video_crf == 18
            and self.audio_lufs is None
            and self.audio_sample_rate is None
            and self.audio_channels is None
            and not self.auto_color
            and self.brightness == 0.0
            and self.contrast == 1.0
            and self.saturation == 1.0
            and self.trim_start_sec == 0.0
            and self.trim_end_sec is None
            and not self.remove_silence
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "NormalizeSettings":
        # Ignore unknown keys; coerce types where possible
        valid_keys = {f for f in cls.__dataclass_fields__.keys()}
        clean = {k: v for k, v in (d or {}).items() if k in valid_keys}
        try:
            return cls(**clean)
        except TypeError:
            return cls()


def _default_settings_file() -> Path:
    from ...config import settings
    p = Path(settings.autosu_settings_file)
    return p


def load_normalize_settings() -> NormalizeSettings:
    p = _default_settings_file()
    if not p.exists():
        return NormalizeSettings()
    try:
        return NormalizeSettings.from_dict(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        return NormalizeSettings()


def save_normalize_settings(settings: NormalizeSettings) -> None:
    p = _default_settings_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(settings.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


__all__ = [
    "NormalizeSettings",
    "load_normalize_settings",
    "save_normalize_settings",
]
