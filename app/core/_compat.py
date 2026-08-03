"""
Minimal compatibility helpers for the ported ffmpeg module.

These replace the legacy `core/app_new_refacter/utils/{platform_compat,settings_path}.py`
and `core/app_new_refacter/models/video.py` dependencies that the original
`ffmpeg.py` relied on, so the engine can run standalone in our new app.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Platform helpers
# ---------------------------------------------------------------------------
def is_windows() -> bool:
    return os.name == "nt"


def is_mac() -> bool:
    return sys.platform == "darwin"


def get_exe_name(base: str) -> str:
    """Return platform-appropriate executable name."""
    if is_windows():
        return f"{base}.exe"
    return base


# ---------------------------------------------------------------------------
# Settings file location
# ---------------------------------------------------------------------------
def get_settings_file() -> Path:
    """Locate autosu_settings.json.

    Order:
    1. `AUTOSU_SETTINGS_FILE` env var (if set)
    2. `~/.autosu-studio/autosu_settings.json` (user home)
    3. `data/autosu_settings.json` (relative to project root, dev mode)
    """
    env_path = os.getenv("AUTOSU_SETTINGS_FILE", "").strip()
    if env_path:
        return Path(env_path).expanduser().resolve()

    home_path = Path.home() / ".autosu-studio" / "autosu_settings.json"
    if home_path.exists():
        return home_path

    # Dev fallback: project_root/data/autosu_settings.json
    project_root = Path(__file__).resolve().parents[2]
    dev_path = project_root / "data" / "autosu_settings.json"
    return dev_path


# ---------------------------------------------------------------------------
# VideoInfo dataclass (replaces app_new_refacter.models.video.VideoInfo)
# ---------------------------------------------------------------------------
@dataclass
class VideoInfo:
    width: int = 0
    height: int = 0
    fps: float = 25.0
    duration: float = 0.0
    has_audio: bool = False
    audio_codec: str | None = None
    video_codec: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


__all__ = [
    "is_windows",
    "is_mac",
    "get_exe_name",
    "get_settings_file",
    "VideoInfo",
]
