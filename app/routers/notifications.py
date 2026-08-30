"""User-scoped persistent notifications."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from ..deps import get_current_user
from ..models.notification import NotificationListResponse, NotificationOut
from ..services import notification_service


router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListResponse)
def list_notifications(
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = Query(default=50, ge=1, le=100),
    unread_only: bool = Query(default=False),
) -> NotificationListResponse:
    rows, unread_count = notification_service.list_notifications(
        user_id=int(user["id"]), limit=limit, unread_only=unread_only
    )
    return NotificationListResponse(
        notifications=[NotificationOut(**row) for row in rows],
        unread_count=unread_count,
    )


@router.post("/read-all")
def read_all(user: Annotated[dict, Depends(get_current_user)]) -> dict:
    return {"ok": True, "updated": notification_service.mark_all_read(user_id=int(user["id"]))}


@router.patch("/{notification_id}/read")
def read_one(
    notification_id: int,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    # Idempotent for an already-read item, but never allows cross-user access.
    row = notification_service.get_notification(notification_id, user_id=int(user["id"]))
    if not row:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="notification not found")
    notification_service.mark_read(notification_id, user_id=int(user["id"]))
    return {"ok": True, "notification": notification_service.get_notification(notification_id, user_id=int(user["id"]))}


__all__ = ["router"]
