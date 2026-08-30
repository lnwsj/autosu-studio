"""Settings for ClipForge backend (env-driven, isolated from parent project)."""
from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    """Pick a per-user data dir that doesn't collide with AutoSu Studio.

    Order:
      1. CLIPFORGE_DATA_DIR env override
      2. %LOCALAPPDATA%\\ClipForge (Windows)
      3. ~/.local/share/clipforge (Linux/Mac)
      4. <exe-dir>/data_clipforge (frozen)
    """
    override = os.getenv("CLIPFORGE_DATA_DIR", "").strip()
    if override:
        return Path(override)

    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", "").strip()
        if local:
            return Path(local) / "ClipForge"

    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg:
        return Path(xdg) / "clipforge"

    home = Path.home()
    if sys.platform == "win32":
        return home / "AppData" / "Local" / "ClipForge"
    return home / ".local" / "share" / "clipforge"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CLIPFORGE_",
        env_file=None,
        case_sensitive=False,
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 55601

    data_dir: Path = Path(_default_data_dir())
    ffmpeg_path: str = ""
    ffprobe_path: str = ""

    whisper_model: str = "small"
    whisper_compute_type: str = "auto"  # auto / int8 / float16 / float32
    whisper_models_dir: Path = Path(_default_data_dir()) / "models"

    max_upload_mb: int = 2048

    cors_origins: str = "http://127.0.0.1:55601,http://localhost:55601"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def output_dir(self) -> Path:
        return self.data_dir / "outputs"

    @property
    def work_dir(self) -> Path:
        return self.data_dir / "work"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def cors_origins_list(self) -> list[str]:
        raw = (self.cors_origins or "").strip()
        if not raw or raw == "*":
            return ["*"] if raw == "*" else []
        return [o.strip() for o in raw.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    s = Settings()
    for d in (s.data_dir, s.upload_dir, s.output_dir, s.work_dir, s.log_dir, s.whisper_models_dir):
        d.mkdir(parents=True, exist_ok=True)
    return s
