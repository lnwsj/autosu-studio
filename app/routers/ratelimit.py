"""
Rate limit info endpoint — shows the current user how many jobs they can still create today.

GET /api/rate_limit → {
  tier, tier_label, limit, used, remaining, resets_at, allowed
}
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from ..deps import get_current_user_optional
from ..services import ratelimit_service


router = APIRouter(prefix="/api/rate_limit", tags=["rate_limit"])


@router.get("")
def get_my_rate_limit(
    request: Request,
    user: Annotated[dict | None, Depends(get_current_user_optional)] = None,
) -> dict:
    """Return the current user's rate-limit state. Always 200 (allowed flag tells UI)."""
    state = ratelimit_service.check_rate_limit(user)
    return {
        "tier": state["tier"],
        "tier_label": state["tier_label"],
        "limit": state["limit"],
        "used": state["used"],
        "remaining": state["remaining"],
        "resets_at": state["resets_at"],
        "allowed": state["allowed"],
        "is_authenticated": bool(user),
    }
