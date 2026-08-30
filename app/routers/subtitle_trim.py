"""Subtitle Trim Silence settings routes (per-user DB).

GET /api/subtitle/trim-settings            — load current user's settings
PUT /api/subtitle/trim-settings            — save current user's settings
GET /api/subtitle/trim-settings/presets    — preset catalog
POST /api/subtitle/trim-settings/preview  — preview without saving (returns normalized)
"""
from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from ..deps import get_current_user
from ..services.subtitle_trim_settings import (
    SUBTITLE_TRIM_SETTINGS_PROFILE,
    SubtitleTrimSettingsStore,
    has_subtitle_trim_keys,
    normalize_subtitle_trim_settings,
    subtitle_trim_presets_catalog,
)


logger = logging.getLogger("autosu.routers.subtitle_trim")

router = APIRouter(prefix="/api/subtitle", tags=["subtitle"])


_store: SubtitleTrimSettingsStore | None = None


def _get_store() -> SubtitleTrimSettingsStore:
    global _store
    if _store is None:
        _store = SubtitleTrimSettingsStore()
    return _store


def _user_id_from_user(current_user: dict) -> int:
    try:
        return int(current_user.get("id") or current_user.get("user_id") or 0)
    except (TypeError, ValueError):
        return 0


@router.get("/trim-settings")
def get_subtitle_trim_settings(
    user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    user_id = _user_id_from_user(user)
    settings = _get_store().get_settings(user_id)
    return {
        "ok": True,
        "user_id": user_id,
        "profile": SUBTITLE_TRIM_SETTINGS_PROFILE,
        "settings": settings,
        "source": "db_or_default",
    }


@router.put("/trim-settings")
def update_subtitle_trim_settings(
    payload: dict[str, Any],
    user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    user_id = _user_id_from_user(user)
    body = payload if isinstance(payload, dict) else {}
    raw_settings = body.get("settings") if isinstance(body.get("settings"), dict) else body
    if not isinstance(raw_settings, dict):
        raise HTTPException(status_code=400, detail="settings must be an object")
    try:
        settings = _get_store().save_settings(user_id, raw_settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True,
        "user_id": user_id,
        "profile": SUBTITLE_TRIM_SETTINGS_PROFILE,
        "settings": settings,
        "source": "db",
    }


@router.get("/trim-settings/presets")
def get_subtitle_trim_presets() -> dict[str, Any]:
    return {
        "ok": True,
        "presets": subtitle_trim_presets_catalog(),
    }


@router.post("/trim-settings/preview")
def preview_subtitle_trim_settings(payload: dict[str, Any]) -> dict[str, Any]:
    """Return normalized settings without persisting. Used by the UI to
    validate a preset selection before the user saves.
    """
    body = payload if isinstance(payload, dict) else {}
    raw_settings = body.get("settings") if isinstance(body.get("settings"), dict) else body
    if not isinstance(raw_settings, dict):
        raise HTTPException(status_code=400, detail="settings must be an object")
    normalized = normalize_subtitle_trim_settings(raw_settings)
    return {
        "ok": True,
        "profile": SUBTITLE_TRIM_SETTINGS_PROFILE,
        "settings": normalized,
    }


def merge_user_subtitle_trim_settings(
    user_id: int,
    settings: dict[str, Any] | None,
) -> dict[str, Any]:
    """Merge per-user DB trim settings into a job settings dict.

    Mirror of tt2026online:
      - If request has any trim_silence_* key → use it (per-job override)
      - Else → fall back to user's stored DB config
      - Always normalize and tag source/profile
    """
    data = dict(settings or {})
    saved = _get_store().get_settings(user_id)
    request_has_keys = has_subtitle_trim_keys(data)
    if request_has_keys:
        overrides = {
            k: v for k, v in data.items()
            if k.startswith("trim_silence_") or k == "trim_silence"
        }
        merged = {**saved, **overrides}
        source = "request"
    else:
        merged = saved
        source = "user_db"
    normalized = normalize_subtitle_trim_settings(merged)
    for key, value in normalized.items():
        data[key] = value
    data["subtitle_trim_settings_profile"] = SUBTITLE_TRIM_SETTINGS_PROFILE
    data["subtitle_trim_settings_source"] = source
    return data


__all__ = ["router", "merge_user_subtitle_trim_settings"]
