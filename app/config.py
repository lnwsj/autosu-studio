"""
AutoSu Studio — Application settings.

Uses pydantic-settings for typed, .env-loaded configuration.
The original code had scattered `os.getenv(...)` calls; this centralises them.
"""
from __future__ import annotations

import os
from pathlib import Path

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
APP_DIR = Path(__file__).resolve().parent.parent  # project root
DATA_DIR = Path(os.getenv("APP_DATA_DIR", str(APP_DIR / "data"))).expanduser().resolve()
UPLOAD_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = DATA_DIR / "outputs"
PREVIEW_DIR = DATA_DIR / "previews"
DB_PATH = DATA_DIR / "autosu.db"


def _ensure_dirs() -> None:
    for path in (DATA_DIR, UPLOAD_DIR, OUTPUT_DIR, PREVIEW_DIR):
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
        populate_by_name=True,
    )

    # ---- Server ----
    app_env: str = Field(default="development")
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=55501)
    app_reload: bool = Field(default=False)
    app_allow_unsafe_paths: bool = Field(default=False)
    public_base_url: str = Field(default="")
    trusted_hosts: str = Field(default="*")
    worker_enabled: bool = Field(default=True)
    upload_max_bytes: int = Field(default=500 * 1024 * 1024, ge=1)
    upload_chunk_bytes: int = Field(default=8 * 1024 * 1024, ge=1024, le=32 * 1024 * 1024)
    auth_rate_limit_per_minute: int = Field(default=20, ge=1, le=1000)
    api_rate_limit_per_minute: int = Field(default=240, ge=1, le=10000)

    # ---- Database ----
    db_path: Path = Field(
        default=DB_PATH,
        validation_alias=AliasChoices("DB_PATH", "APP_DB_PATH"),
    )

    # ---- Auth ----
    auth_required: bool = Field(default=True)
    auth_secret: str = Field(
        default="autosu-studio-change-me-in-production",
        validation_alias=AliasChoices("AUTH_SECRET", "APP_AUTH_SECRET"),
    )
    auth_access_ttl_sec: int = Field(
        default=60 * 15,
        validation_alias=AliasChoices("AUTH_ACCESS_TTL_SEC", "APP_AUTH_ACCESS_TTL_SEC"),
    )  # 15 min
    auth_refresh_ttl_sec: int = Field(
        default=60 * 60 * 24 * 30,
        validation_alias=AliasChoices("AUTH_REFRESH_TTL_SEC", "APP_AUTH_REFRESH_TTL_SEC"),
    )  # 30 days
    # bcrypt rounds (12 = good default; raise to 14 for prod if CPU allows)
    bcrypt_rounds: int = Field(
        default=12,
        validation_alias=AliasChoices("BCRYPT_ROUNDS", "APP_BCRYPT_ROUNDS"),
    )
    guest_enabled: bool = Field(default=False)
    gallery_enabled: bool = Field(default=False)
    webhooks_enabled: bool = Field(default=False)
    realtime_enabled: bool = Field(default=False)

    # ---- CORS ----
    cors_origins: str = Field(default="*")  # comma-separated; "*" = allow all

    # ---- FFmpeg ----
    ffmpeg_path: str = Field(
        default="", validation_alias=AliasChoices("FFMPEG_PATH", "APP_FFMPEG_PATH")
    )
    ffprobe_path: str = Field(
        default="", validation_alias=AliasChoices("FFPROBE_PATH", "APP_FFPROBE_PATH")
    )
    ffmpeg_global_max: int = Field(
        default=3,
        validation_alias=AliasChoices("FFMPEG_GLOBAL_MAX", "APP_FFMPEG_GLOBAL_MAX"),
    )
    forced_video_encoder: str = Field(
        default="",
        validation_alias=AliasChoices(
            "FORCED_VIDEO_ENCODER",
            "APP_FORCED_VIDEO_ENCODER",
            "APP_FORCE_VIDEO_ENCODER",
        ),
    )  # e.g. "h264_nvenc"

    # ---- Whisper / autosu_engine ----
    whisper_model: str = Field(
        default="large",
        validation_alias=AliasChoices("WHISPER_MODEL", "APP_WHISPER_MODEL"),
    )  # tiny|base|small|medium|large|pathumma
    subtitle_model_allowlist: str = Field(
        default="*",
        validation_alias=AliasChoices(
            "SUBTITLE_MODEL_ALLOWLIST",
            "APP_SUBTITLE_MODEL_ALLOWLIST",
        ),
    )
    whisper_models_dir: Path = Field(
        default=APP_DIR / "models" / "whisper",
        validation_alias=AliasChoices("WHISPER_MODELS_DIR", "APP_WHISPER_MODELS_DIR"),
    )
    whisper_unload_after_run: bool = Field(
        default=True,
        validation_alias=AliasChoices("WHISPER_UNLOAD_AFTER_RUN", "APP_WHISPER_UNLOAD_AFTER_RUN"),
    )
    whisper_cache_max_models: int = Field(
        default=2,
        validation_alias=AliasChoices("WHISPER_CACHE_MAX_MODELS", "APP_WHISPER_CACHE_MAX_MODELS"),
    )
    whisper_idle_unload_seconds: float = Field(
        default=300.0,
        validation_alias=AliasChoices("WHISPER_IDLE_UNLOAD_SECONDS", "APP_WHISPER_IDLE_UNLOAD_SECONDS"),
    )

    # ---- Pathumma (Thai-specialized Whisper large-v3) ----
    # Sprint 4: replaces "large" for Thai content. Uses HF transformers + safetensors.
    # Same speed (~0.27x RTF), much better Thai accuracy, smaller download (2.9GB).
    pathumma_models_dir: Path = Field(default=APP_DIR / "models" / "pathumma")

    # ---- Spellfix (M3 — OpenAI-compatible by default) ----
    # M3 (MiniMax-M3) is the latest M-series model: 1M context, agentic reasoning,
    # tool use, and prompt caching (cache reads at $0.14/M).
    # Set MINIMAX_API_STYLE=anthropic to use the Anthropic Messages API instead.
    # All envs are also read directly by the engine (legacy compatibility).
    spellfix_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "SPELLFIX_ENABLED",
            "AUTOSU_MINIMAX_SPELLFIX_ENABLED",
        ),
    )
    spellfix_base_url: str = Field(default="")
    spellfix_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("SPELLFIX_API_KEY", "MINIMAX_API_KEY"),
    )
    spellfix_model: str = Field(default="MiniMax-M3")
    spellfix_api_style: str = Field(default="openai")  # openai | anthropic
    spellfix_timeout_sec: float = Field(default=60.0)
    spellfix_max_retries: int = Field(default=3)
    spellfix_prompt_cache: bool = Field(default=True)

    # ---- Subtitle defaults ----
    autosu_settings_file: Path = Field(default=DATA_DIR / "autosu_settings.json")
    normalize_settings_file: Path = Field(default=DATA_DIR / "normalize_settings.json")

    # ---- Retention ----
    output_retention_minutes: int = Field(
        default=60 * 24,
        validation_alias=AliasChoices("OUTPUT_RETENTION_MINUTES", "APP_OUTPUT_RETENTION_MINUTES"),
    )  # 24h default
    input_retention_hours: int = Field(
        default=0,
        validation_alias=AliasChoices("INPUT_RETENTION_HOURS", "APP_INPUT_RETENTION_HOURS"),
    )  # 0 = keep forever

    # ---- Worker ----
    worker_max_concurrency: int = Field(
        default=1,
        validation_alias=AliasChoices("WORKER_MAX_CONCURRENCY", "APP_WORKER_MAX_CONCURRENCY"),
    )
    worker_poll_interval: float = Field(
        default=1.0,
        validation_alias=AliasChoices("WORKER_POLL_INTERVAL", "APP_WORKER_POLL_INTERVAL"),
    )
    stale_job_recovery_minutes: int = Field(
        default=30,
        validation_alias=AliasChoices("STALE_JOB_RECOVERY_MINUTES", "APP_STALE_JOB_RECOVERY_MINUTES"),
    )

    @model_validator(mode="after")
    def validate_runtime_security(self) -> "Settings":
        """Fail closed when a production process is configured unsafely.

        Older deployments used ``APP_AUTH_SECRET`` while the field originally
        read only ``AUTH_SECRET``.  The AliasChoices above preserves both names;
        this validator ensures neither an absent nor a predictable value can
        silently start in production again.
        """
        env = self.app_env.strip().lower()
        if env in {"production", "prod"}:
            weak = {
                "",
                "autosu-studio-change-me-in-production",
                "autosu-studio-change-me-please-this-is-not-secure",
                "change-me",
            }
            if self.auth_secret.strip() in weak or len(self.auth_secret.strip()) < 48:
                raise ValueError("production requires a non-default AUTH_SECRET of at least 48 characters")
            if self.cors_origins_list == ["*"]:
                raise ValueError("production requires explicit CORS_ORIGINS")
            if self.trusted_hosts_list == ["*"]:
                raise ValueError("production requires explicit TRUSTED_HOSTS")
            if self.guest_enabled or self.gallery_enabled or self.webhooks_enabled or self.realtime_enabled:
                raise ValueError(
                    "guest, gallery, webhooks, and query-token realtime are fail-closed in production"
                )
            allowed_models = self.subtitle_model_allowlist_list
            configured_model = self.whisper_model.strip().lower()
            if allowed_models == ["*"]:
                raise ValueError("production requires an explicit SUBTITLE_MODEL_ALLOWLIST")
            if configured_model not in allowed_models:
                raise ValueError("WHISPER_MODEL must be included in SUBTITLE_MODEL_ALLOWLIST")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        raw = (self.cors_origins or "").strip()
        if not raw or raw == "*":
            return ["*"]
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    @property
    def trusted_hosts_list(self) -> list[str]:
        raw = (self.trusted_hosts or "").strip()
        if not raw or raw == "*":
            return ["*"]
        return [host.strip() for host in raw.split(",") if host.strip()]

    @property
    def subtitle_model_allowlist_list(self) -> list[str]:
        raw = (self.subtitle_model_allowlist or "").strip().lower()
        if not raw or raw == "*":
            return ["*"]
        return list(dict.fromkeys(model.strip() for model in raw.split(",") if model.strip()))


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
    "PREVIEW_DIR",
    "DB_PATH",
    "settings",
    "FORCED_VIDEO_ENCODER",
]
