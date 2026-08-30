"""Per-user Subtitle Trim Silence settings (DB-backed).

Stores the user's preferred silence-trim parameters for the AutoSu
subtitle flow. Engine wired via `build_runtime_subtitle_trim_settings`.

Schema: one row per user_id, settings_json blob (works for SQLite + MySQL).
"""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from typing import Any

from ..db import _utc_now, get_connection


logger = logging.getLogger("autosu.subtitle_trim_settings")


# ---------------------------------------------------------------------------
# Profile + defaults
# ---------------------------------------------------------------------------
SUBTITLE_TRIM_SETTINGS_PROFILE = "subtitle_trim_silence_v1"

SUBTITLE_TRIM_DEFAULTS: dict[str, Any] = {
    "trim_silence": False,            # default OFF — opt-in only
    "trim_silence_threshold_db": -40.0,
    "trim_silence_min_silence_sec": 0.5,
    "trim_silence_margin_sec": 0.0,
    "trim_silence_min_keep_sec": 0.08,
    "trim_silence_min_output_sec": 1.0,
    "trim_silence_preset": "keep_quiet",  # keep_quiet | aggressive | conservative | custom
}

SUBTITLE_TRIM_KEYS = frozenset(SUBTITLE_TRIM_DEFAULTS.keys())


# ---------------------------------------------------------------------------
# Coercers
# ---------------------------------------------------------------------------
def _to_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def _to_float(value: Any, default: float, min_value: float, max_value: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = float(default)
    return max(min_value, min(max_value, number))


def _to_str(value: Any, default: str, allowed: set[str]) -> str:
    text = str(value or default).strip().lower()
    return text if text in allowed else default


def normalize_subtitle_trim_settings(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    """Normalize a settings dict, filling missing keys from defaults."""
    data = {**SUBTITLE_TRIM_DEFAULTS, **(raw or {})}
    return {
        "trim_silence": _to_bool(data.get("trim_silence"), False),
        "trim_silence_threshold_db": _to_float(
            data.get("trim_silence_threshold_db"), -40.0, -90.0, 0.0
        ),
        "trim_silence_min_silence_sec": _to_float(
            data.get("trim_silence_min_silence_sec"), 0.5, 0.05, 30.0
        ),
        "trim_silence_margin_sec": _to_float(
            data.get("trim_silence_margin_sec"), 0.0, 0.0, 5.0
        ),
        "trim_silence_min_keep_sec": _to_float(
            data.get("trim_silence_min_keep_sec"), 0.08, 0.0, 5.0
        ),
        "trim_silence_min_output_sec": _to_float(
            data.get("trim_silence_min_output_sec"), 1.0, 0.0, 60.0
        ),
        "trim_silence_preset": _to_str(
            data.get("trim_silence_preset"),
            "keep_quiet",
            {"keep_quiet", "aggressive", "conservative", "custom"},
        ),
    }


def has_subtitle_trim_keys(settings: dict[str, Any] | None) -> bool:
    """Return True if `settings` contains any trim_silence key (per-job override)."""
    if not isinstance(settings, dict):
        return False
    return any(key in settings for key in SUBTITLE_TRIM_KEYS)


# ---------------------------------------------------------------------------
# Store (per-user CRUD)
# ---------------------------------------------------------------------------
class SubtitleTrimSettingsStore:
    """Per-user storage for Subtitle Trim Silence settings."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        conn = get_connection()
        if not _table_exists(conn, "subtitle_trim_settings"):
            _create_table(conn)
            logger.info("Created subtitle_trim_settings table")
        try:
            conn.commit()
        except Exception:
            pass

    def get_settings(self, user_id: Any) -> dict[str, Any]:
        owner_id = _normalize_user_id(user_id)
        if owner_id <= 0:
            return normalize_subtitle_trim_settings()
        with self._lock:
            conn = get_connection()
            row = conn.execute(
                "SELECT settings_json FROM subtitle_trim_settings WHERE user_id = ?",
                (owner_id,),
            ).fetchone()
        if not row:
            return normalize_subtitle_trim_settings()
        raw_value = _row_get(row, "settings_json") or ""
        try:
            decoded = json.loads(raw_value) if raw_value else {}
        except (TypeError, ValueError):
            decoded = {}
        return normalize_subtitle_trim_settings(decoded if isinstance(decoded, dict) else {})

    def save_settings(self, user_id: Any, settings: dict[str, Any]) -> dict[str, Any]:
        owner_id = _normalize_user_id(user_id)
        if owner_id <= 0:
            raise ValueError("invalid user_id")
        normalized = normalize_subtitle_trim_settings(settings)
        payload = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
        now = _utc_now()
        with self._lock:
            conn = get_connection()
            existing = conn.execute(
                "SELECT 1 FROM subtitle_trim_settings WHERE user_id = ? LIMIT 1",
                (owner_id,),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE subtitle_trim_settings "
                    "SET settings_json = ?, updated_at = ? WHERE user_id = ?",
                    (payload, now, owner_id),
                )
            else:
                conn.execute(
                    "INSERT INTO subtitle_trim_settings "
                    "(user_id, settings_json, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (owner_id, payload, now, now),
                )
            conn.commit()
        return normalized


# ---------------------------------------------------------------------------
# Runtime dataclass + builder
# ---------------------------------------------------------------------------
@dataclass
class SubtitleTrimRuntime:
    trim_silence: bool = False
    trim_silence_threshold_db: float = -40.0
    trim_silence_min_silence_sec: float = 0.5
    trim_silence_margin_sec: float = 0.0
    trim_silence_min_keep_sec: float = 0.08
    trim_silence_min_output_sec: float = 1.0
    trim_silence_preset: str = "keep_quiet"

    def to_dict(self) -> dict[str, Any]:
        return {
            "trim_silence": self.trim_silence,
            "trim_silence_threshold_db": self.trim_silence_threshold_db,
            "trim_silence_min_silence_sec": self.trim_silence_min_silence_sec,
            "trim_silence_margin_sec": self.trim_silence_margin_sec,
            "trim_silence_min_keep_sec": self.trim_silence_min_keep_sec,
            "trim_silence_min_output_sec": self.trim_silence_min_output_sec,
            "trim_silence_preset": self.trim_silence_preset,
        }


def build_runtime_subtitle_trim_settings(
    user_id: int | None = None,
    job_settings: dict[str, Any] | None = None,
) -> SubtitleTrimRuntime:
    """Resolve per-user DB defaults + per-job overrides into a runtime object."""
    merged: dict[str, Any] = {}
    if user_id is not None:
        try:
            store = SubtitleTrimSettingsStore()
            merged = store.get_settings(int(user_id))
        except Exception as exc:
            logger.warning("Failed to load user subtitle trim settings: %s", exc)
            merged = {}
    # Per-job overrides win
    if isinstance(job_settings, dict):
        for key in SUBTITLE_TRIM_DEFAULTS:
            value = job_settings.get(key)
            if value is not None:
                merged[key] = value
    normalized = normalize_subtitle_trim_settings(merged)
    return SubtitleTrimRuntime(
        trim_silence=bool(normalized.get("trim_silence", False)),
        trim_silence_threshold_db=float(normalized.get("trim_silence_threshold_db", -40.0)),
        trim_silence_min_silence_sec=float(normalized.get("trim_silence_min_silence_sec", 0.5)),
        trim_silence_margin_sec=float(normalized.get("trim_silence_margin_sec", 0.0)),
        trim_silence_min_keep_sec=float(normalized.get("trim_silence_min_keep_sec", 0.08)),
        trim_silence_min_output_sec=float(normalized.get("trim_silence_min_output_sec", 1.0)),
        trim_silence_preset=str(normalized.get("trim_silence_preset", "keep_quiet")),
    )


# ---------------------------------------------------------------------------
# Presets catalog
# ---------------------------------------------------------------------------
SUBTITLE_TRIM_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "id": "keep_quiet",
        "name": "Keep quiet audio (-40dB)",
        "description": "Keep soft audio; trim only obvious silence (recommended)",
        "threshold_db": -40.0,
        "min_silence_sec": 0.5,
    },
    {
        "id": "aggressive",
        "name": "Aggressive (-35dB)",
        "description": "Trim even soft audio; good for noisy videos",
        "threshold_db": -35.0,
        "min_silence_sec": 0.4,
    },
    {
        "id": "conservative",
        "name": "Conservative (-45dB)",
        "description": "Keep as much audio as possible; trim only dead silence",
        "threshold_db": -45.0,
        "min_silence_sec": 0.7,
    },
    {
        "id": "custom",
        "name": "Custom",
        "description": "Set values manually",
        "threshold_db": -40.0,
        "min_silence_sec": 0.5,
    },
)


def subtitle_trim_presets_catalog() -> list[dict[str, Any]]:
    return [dict(item) for item in SUBTITLE_TRIM_PRESETS]


# ---------------------------------------------------------------------------
# Schema bootstrap helpers
# ---------------------------------------------------------------------------
def _table_exists(conn, table_name: str) -> bool:
    """Check whether a table exists using backend-appropriate introspection."""
    try:
        from .db import DB_BACKEND as _BACKEND
        if _BACKEND == "mysql":
            cur = conn.cursor()
            cur.execute(
                "SELECT 1 FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = ?",
                (table_name,),
            )
            return cur.fetchone() is not None
        # SQLite path
        rows = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        ).fetchone()
        return rows is not None
    except Exception as exc:
        logger.debug("_table_exists(%s) failed: %s", table_name, exc)
        return False


def _create_table(conn) -> None:
    """Create the subtitle_trim_settings table for the current backend."""
    from ..db import DB_BACKEND as _BACKEND
    if _BACKEND == "mysql":
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subtitle_trim_settings (
                user_id BIGINT NOT NULL PRIMARY KEY,
                settings_json TEXT NOT NULL,
                created_at VARCHAR(64) NOT NULL DEFAULT '',
                updated_at VARCHAR(64) NOT NULL DEFAULT '',
                INDEX idx_subtitle_trim_user (user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
    else:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subtitle_trim_settings (
                user_id INTEGER PRIMARY KEY,
                settings_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_subtitle_trim_updated "
            "ON subtitle_trim_settings(updated_at)"
        )


def _normalize_user_id(user_id: Any) -> int:
    try:
        return int(user_id)
    except (TypeError, ValueError):
        return 0


def _row_get(row: Any, key: str) -> Any:
    """Get a column from either dict (MySQL DictCursor) or sqlite3.Row."""
    if isinstance(row, dict):
        return row.get(key)
    try:
        return row[key]
    except (KeyError, IndexError):
        # Fallback: tuple access by column name lookup
        try:
            return row[row.keys().index(key)]
        except Exception:
            return None


__all__ = [
    "SUBTITLE_TRIM_SETTINGS_PROFILE",
    "SUBTITLE_TRIM_DEFAULTS",
    "SUBTITLE_TRIM_KEYS",
    "SUBTITLE_TRIM_PRESETS",
    "SubtitleTrimSettingsStore",
    "SubtitleTrimRuntime",
    "build_runtime_subtitle_trim_settings",
    "normalize_subtitle_trim_settings",
    "has_subtitle_trim_keys",
    "subtitle_trim_presets_catalog",
]
