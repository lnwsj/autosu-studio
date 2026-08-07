"""Pydantic schemas for webhooks (outbound event delivery)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


# Supported event types — keep in sync with webhook_service.EVENT_TYPES.
EventType = Literal[
    "job.created",
    "job.started",
    "job.done",
    "job.error",
    "job.cancelled",
]


# ---------------------------------------------------------------------------
# Input
# ---------------------------------------------------------------------------
class WebhookCreate(BaseModel):
    """Body for POST /api/me/webhooks."""

    url: HttpUrl
    events: list[EventType] | Literal["*"] = "*"
    description: str = Field(default="", max_length=200)


class WebhookUpdate(BaseModel):
    """Body for PATCH /api/me/webhooks/{id}."""

    url: HttpUrl | None = None
    events: list[EventType] | Literal["*"] | None = None
    active: bool | None = None
    description: str | None = Field(default=None, max_length=200)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
class WebhookOut(BaseModel):
    """Webhook metadata — never includes the secret."""

    id: int
    url: str
    events: list[str]
    active: bool
    description: str = ""
    created_at: str
    last_triggered_at: str = ""
    last_status: int = 0


class WebhookCreated(WebhookOut):
    """Returned exactly once at creation — includes the plaintext secret."""

    secret: str


class WebhookDelivery(BaseModel):
    """Single delivery attempt — for the Webhook UI history view."""

    id: int
    event_type: str
    job_id: str = ""
    status_code: int = 0
    attempt: int = 0
    error: str = ""
    delivered_at: str = ""
    created_at: str


__all__ = [
    "EventType",
    "WebhookCreate",
    "WebhookUpdate",
    "WebhookOut",
    "WebhookCreated",
    "WebhookDelivery",
]