"""
AutoSu router — /api/autosu/{settings, templates, runtime}
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from ..deps import get_current_user
from ..models.autosu import (
    AutoSuSettings as AutoSuSettingsModel,
    AutoSuSettingsResponse,
    AutoSuSettingsUpdate,
    AutoSuRuntime,
)
from ..services import autosu_service


router = APIRouter(prefix="/api/autosu", tags=["autosu"])


@router.get("/settings", response_model=AutoSuSettingsResponse)
def get_settings(_: Annotated[dict, Depends(get_current_user)]) -> AutoSuSettingsResponse:
    return autosu_service.get_settings()


@router.put("/settings", response_model=AutoSuSettingsModel)
def update_settings(
    payload: AutoSuSettingsUpdate,
    _: Annotated[dict, Depends(get_current_user)],
) -> AutoSuSettingsModel:
    return autosu_service.update_settings(payload)


@router.get("/templates")
def get_templates(_: Annotated[dict, Depends(get_current_user)]) -> dict:
    return {"templates": [t.model_dump() for t in autosu_service.list_templates()]}


@router.get("/runtime", response_model=AutoSuRuntime)
def get_runtime(_: Annotated[dict, Depends(get_current_user)]) -> AutoSuRuntime:
    return autosu_service.get_runtime()
