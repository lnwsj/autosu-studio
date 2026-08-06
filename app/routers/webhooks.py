"""Webhooks router — /api/me/webhooks (Sprint 5).

Allows users to register HTTP endpoints that receive signed POSTs when
job events occur (created, started, done, error, cancelled).

Security model:
- Each webhook gets its own 32-byte signing secret (shown once at creation).
- Every delivery is signed: `X-AutoSu-Signature: sha256=<hex>` over the
  raw request body using the secret. Receivers MUST verify this before
  trusting the payload.
- Headers included: X-AutoSu-Event, X-AutoSu-Delivery (UUID), X-AutoSu-Timestamp.

Delivery semantics:
- Best-effort with retries (3 attempts, exponential backoff).
- 4xx (except 408, 429) = permanent failure, no retry.
- Every attempt recorded in webhook_deliveries for audit.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from ..deps import get_current_user
from ..config import settings
from ..models.webhook import (
    WebhookCreate,
    WebhookCreated,
    WebhookDelivery,
    WebhookOut,
    WebhookUpdate,
)
from ..services import webhook_service


def _webhooks_enabled() -> None:
    if not settings.webhooks_enabled:
        raise HTTPException(status_code=404, detail="webhooks_disabled")


router = APIRouter(
    prefix="/api/me/webhooks",
    tags=["webhooks"],
    dependencies=[Depends(_webhooks_enabled)],
)


@router.get("", response_model=list[WebhookOut])
def list_webhooks(
    user: Annotated[dict, Depends(get_current_user)],
) -> list[WebhookOut]:
    return [WebhookOut(**w) for w in webhook_service.list_webhooks(int(user["id"]))]


@router.post("", response_model=WebhookCreated, status_code=201)
def create_webhook(
    payload: WebhookCreate,
    user: Annotated[dict, Depends(get_current_user)],
) -> WebhookCreated:
    # pydantic HttpUrl validation already happened; coerce to str
    url = str(payload.url)
    events = payload.events
    d = webhook_service.create_webhook(
        user_id=int(user["id"]),
        url=url,
        events=events,
        description=payload.description,
    )
    return WebhookCreated(**d)


@router.get("/{webhook_id}", response_model=WebhookOut)
def get_webhook(
    webhook_id: int,
    user: Annotated[dict, Depends(get_current_user)],
) -> WebhookOut:
    wh = webhook_service.get_webhook(webhook_id, user_id=int(user["id"]))
    if not wh:
        raise HTTPException(status_code=404, detail="webhook not found")
    return WebhookOut(**wh)


@router.patch("/{webhook_id}", response_model=WebhookOut)
def update_webhook(
    webhook_id: int,
    payload: WebhookUpdate,
    user: Annotated[dict, Depends(get_current_user)],
) -> WebhookOut:
    fields = payload.model_dump(exclude_unset=True)
    if "url" in fields and fields["url"] is not None:
        fields["url"] = str(fields["url"])
    wh = webhook_service.update_webhook(
        webhook_id, user_id=int(user["id"]), **fields,
    )
    if not wh:
        raise HTTPException(status_code=404, detail="webhook not found")
    return WebhookOut(**wh)


@router.delete("/{webhook_id}")
def delete_webhook(
    webhook_id: int,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    ok = webhook_service.delete_webhook(webhook_id, user_id=int(user["id"]))
    if not ok:
        raise HTTPException(status_code=404, detail="webhook not found")
    return {"ok": True, "deleted_id": int(webhook_id)}


@router.get("/{webhook_id}/deliveries", response_model=list[WebhookDelivery])
def list_deliveries(
    webhook_id: int,
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = 50,
) -> list[WebhookDelivery]:
    items = webhook_service.list_deliveries(
        webhook_id, user_id=int(user["id"]), limit=limit,
    )
    return [WebhookDelivery(**i) for i in items]


@router.post("/{webhook_id}/test", status_code=202)
def test_webhook(
    webhook_id: int,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    ok = webhook_service.dispatch_test(webhook_id, user_id=int(user["id"]))
    if not ok:
        raise HTTPException(status_code=404, detail="webhook not found")
    return {
        "ok": True,
        "message": "Test delivery scheduled. Check the deliveries endpoint for the result.",
    }


__all__ = ["router"]
