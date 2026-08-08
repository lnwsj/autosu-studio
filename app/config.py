"""
AutoSu Studio — Application settings.

Uses pydantic-settings for typed, .env-loaded configuration.
The original code had scattered `os.getenv(...)` calls; this centralises them.
"""
from __future__ import annotations

import logging
import secrets
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# ---------------------------------------------------------------------------
# SECURITY (2026-08-08): The list of well-known default secrets that MUST
# be replaced before the server will start. These appear in shipped .env
# files and docs — anyone who copies them inherits the same JWT signing
# key, which lets them forge tokens for any user.
# ---------------------------------------------------------------------------
_KNOWN_INSECURE_SECRETS: frozenset[str] = frozenset(
    {
        "autosu-studio-change-me-in-production",
        "change-me-in-prod-32chars-min",
        "change-me-on-first-run",
        "change-me-on-first-run-please",
        "change-me-on-first-run-please-this-is-not-secure",
        "secret",
        "changeme",
        "",
    }
)


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
# When frozen (PyInstaller onefile), sys._MEIPASS is the bundle's temp dir
# where static/ and bundled ffmpeg live. The runtime data dir (db, uploads,
# outputs) should live next to the .exe so it persists across runs.
import sys as _sys

if getattr(_sys, "frozen", False):
    _BUNDLE_DIR = Path(_sys._MEIPASS)  # type: ignore[attr-defined]
    APP_DIR = Path(_sys.executable).resolve().parent
    DATA_DIR = APP_DIR / "data"
    UPLOAD_DIR = DATA_DIR / "uploads"
    OUTPUT_DIR = DATA_DIR / "outputs"
    DB_PATH = DATA_DIR / "autosu.db"
else:
    _BUNDLE_DIR = Path(__file__).resolve().parent.parent
    APP_DIR = _BUNDLE_DIR
    DATA_DIR = APP_DIR / "data"
    UPLOAD_DIR = DATA_DIR / "uploads"
    OUTPUT_DIR = DATA_DIR / "outputs"
    DB_PATH = DATA_DIR / "autosu.db"


def get_bundle_dir() -> Path:
    """Return the PyInstaller bundle dir (or project root in dev)."""
    return _BUNDLE_DIR


def _ensure_dirs() -> None:
    for path in (DATA_DIR, UPLOAD_DIR, OUTPUT_DIR):
        path.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Settings (pydantic-settings, .env loaded automatically)
# ---------------------------------------------------------------------------
class Settings(BaseSettings):
    """Typed runtime settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- Server ----
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=55501)
    app_reload: bool = Field(default=False)
    app_allow_unsafe_paths: bool = Field(default=False)

    # ---- Database ----
    db_path: Path = Field(default=DB_PATH)

    # ---- Auth ----
    auth_required: bool = Field(default=True)
    auth_secret: str = Field(default="autosu-studio-change-me-in-production")
    auth_access_ttl_sec: int = Field(default=60 * 15)  # 15 min
    auth_refresh_ttl_sec: int = Field(default=60 * 60 * 24 * 30)  # 30 days
    # bcrypt rounds (12 = good default; raise to 14 for prod if CPU allows)
    bcrypt_rounds: int = Field(default=12)

    # SECURITY (2026-08-08): when True, the app will not start with a known
    # default / shipped .env secret. Set APP_AUTH_ALLOW_INSECURE_DEFAULT=1
    # to override (for local dev / dist_exe first-run, see scripts/init_dist_exe.py).
    auth_refuse_insecure_default: bool = Field(default=True)

    # ---- CORS ----
    cors_origins: str = Field(default="*")  # comma-separated; "*" = allow all

    # ---- FFmpeg ----
    ffmpeg_path: str = Field(default="")
    ffprobe_path: str = Field(default="")
    ffmpeg_global_max: int = Field(default=3)
    forced_video_encoder: str = Field(default="")  # e.g. "h264_nvenc"

    # ---- Whisper / autosu_engine ----
    # Default model is "pathumma" (Thai-specialized Whisper large-v3 from NECTEC)
    # which gives the best Thai accuracy. The engine has a VRAM-aware fallback
    # that auto-switches to medium/small if the GPU doesn't have enough VRAM.
    whisper_model: str = Field(default="pathumma")  # pathumma|tiny|base|small|medium|large
    whisper_models_dir: Path = Field(default=APP_DIR / "models" / "whisper")
    whisper_unload_after_run: bool = Field(default=True)
    whisper_cache_max_models: int = Field(default=2)
    whisper_idle_unload_seconds: float = Field(default=300.0)

    # ---- Pathumma (Thai-specialized Whisper large-v3) ----
    # Sprint 4: replaces "large" for Thai content. Uses HF transformers + safetensors.
    # Same speed (~0.27x RTF), much better Thai accuracy, smaller download (2.9GB).
    pathumma_models_dir: Path = Field(default=APP_DIR / "models" / "pathumma")

    # ---- Spellfix (M3 — OpenAI-compatible by default) ----
    # M3 (MiniMax-M3) is the latest M-series model: 1M context, agentic reasoning,
    # tool use, and prompt caching (cache reads at $0.14/M).
    # Set MINIMAX_API_STYLE=anthropic to use the Anthropic Messages API instead.
    # All envs are also read directly by the engine (legacy compatibility).
    spellfix_enabled: bool = Field(default=True)
    spellfix_base_url: str = Field(default="")
    spellfix_api_key: str = Field(default="")
    spellfix_model: str = Field(default="MiniMax-M3")
    spellfix_api_style: str = Field(default="openai")  # openai | anthropic
    spellfix_timeout_sec: float = Field(default=60.0)
    spellfix_max_retries: int = Field(default=3)
    spellfix_prompt_cache: bool = Field(default=True)

    # ---- Subtitle defaults ----
    autosu_settings_file: Path = Field(default=DATA_DIR / "autosu_settings.json")

    # ---- Retention ----
    output_retention_minutes: int = Field(default=60 * 24)  # 24h default
    input_retention_hours: int = Field(default=0)  # 0 = keep forever

    # ---- Worker ----
    worker_max_concurrency: int = Field(default=1)
    worker_poll_interval: float = Field(default=1.0)
    stale_job_recovery_minutes: int = Field(default=30)

    @property
    def cors_origins_list(self) -> list[str]:
        raw = (self.cors_origins or "").strip()
        if not raw or raw == "*":
            return ["*"]
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    @property
    def auth_secret_is_known_insecure(self) -> bool:
        """True if the active auth_secret is in the shipped-default blocklist."""
        return str(self.auth_secret or "").strip().lower() in _KNOWN_INSECURE_SECRETS


def generate_random_secret(nbytes: int = 48) -> str:
    """Generate a URL-safe random secret suitable for JWT signing."""
    return secrets.token_urlsafe(nbytes)


# Eagerly create runtime dirs at import time.
_ensure_dirs()

# Module-level singleton (FastAPI convention).
settings = Settings()


# Back-compat shims for the ported autosu_engine module.
# The original `backend.config` exposed module-level constants; the engine
# imports `APP_DIR` and `FORCED_VIDEO_ENCODER` directly.
APP_DIR = APP_DIR  # noqa: F811 (alias)
FORCED_VIDEO_ENCODER = settings.forced_video_encoder


__all__ = [
    "APP_DIR",
    "DATA_DIR",
    "UPLOAD_DIR",
    "OUTPUT_DIR",
    "DB_PATH",
    "settings",
    "FORCED_VIDEO_ENCODER",
    "generate_random_secret",
]
