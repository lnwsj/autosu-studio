"""
Rate limiting service — controls how many jobs a user can create per day.

Tiered limits:
- guest (auto-created, never signed up): 20 clips/day
- user (signed up free):                  50 clips/day
- pro (signed up paid):                   unlimited (-1)
- admin:                                   unlimited (-1)

"Day" is in UTC. Resets at 00:00 UTC.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..db import get_connection


# Tier configuration — (limit_per_day, label)
TIER_LIMITS: dict[str, tuple[int, str]] = {
    "guest": (20, "Guest"),
    "user": (50, "Free"),
    "pro": (-1, "Pro"),
    "admin": (-1, "Admin"),
}

DEFAULT_TIER = "guest"
DAILY_WINDOW = 24 * 60 * 60  # seconds


def get_user_tier(user: dict[str, Any] | None) -> str:
    """Extract tier name from a user dict (role+plan)."""
    if not user:
        return DEFAULT_TIER
    role = str(user.get("role", "")).strip().lower()
    plan = str(user.get("plan", "")).strip().lower()
    # Admins are always unlimited
    if role == "admin":
        return "admin"
    # Pro plan = unlimited regardless of role
    if plan == "pro":
        return "pro"
    # Guests
    if role == "guest":
        return "guest"
    return "user"


def get_limit(tier: str) -> int:
    """Return per-day limit. -1 = unlimited."""
    return TIER_LIMITS.get(tier, TIER_LIMITS[DEFAULT_TIER])[0]


def _day_key() -> str:
    """UTC date string YYYY-MM-DD — used to group jobs by 'today'."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def count_jobs_today(user_id: int) -> int:
    """Count how many jobs this user has created since 00:00 UTC today.

    NOTE: We force ``conn.commit()`` before the SELECT to ensure we see the
    latest committed data — the per-thread connection cache can otherwise
    serve a stale REPEATABLE READ snapshot.
    """
    conn = get_connection()
    today = _day_key()
    try:
        # Force a fresh read by committing any pending transaction
        try:
            conn.commit()
        except Exception:
            pass
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM jobs WHERE user_id = %s AND created_at >= %s",
            (user_id, today),
        ).fetchone()
        if row is None:
            return 0
        return int(row["n"] if isinstance(row, dict) else row[0])
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return 0


def check_rate_limit(user: dict[str, Any] | None) -> dict[str, Any]:
    """Check if a user can create another job today.

    Returns a dict with:
      - allowed: bool
      - tier: str
      - limit: int (-1 = unlimited)
      - used: int
      - remaining: int (-1 = unlimited)
      - resets_at: str (ISO) or '' if unlimited
      - reason: str (only set when allowed=False)
    """
    tier = get_user_tier(user)
    limit = get_limit(tier)

    # Unlimited tier
    if limit < 0:
        return {
            "allowed": True,
            "tier": tier,
            "tier_label": TIER_LIMITS[tier][1],
            "limit": -1,
            "used": 0,
            "remaining": -1,
            "resets_at": "",
        }

    # Limited tier — count today's usage
    user_id = int((user or {}).get("id", 0))
    used = count_jobs_today(user_id)
    remaining = max(limit - used, 0)
    allowed = used < limit

    # Compute next reset (next 00:00 UTC)
    now = datetime.now(timezone.utc)
    next_day = datetime(now.year, now.month, now.day, tzinfo=timezone.utc).replace(
        day=now.day
    )
    # Advance to next UTC midnight
    from datetime import timedelta
    next_midnight = (now.replace(hour=0, minute=0, second=0, microsecond=0)
                     + timedelta(days=1))
    resets_at = next_midnight.isoformat()

    return {
        "allowed": allowed,
        "tier": tier,
        "tier_label": TIER_LIMITS[tier][1],
        "limit": limit,
        "used": used,
        "remaining": remaining,
        "resets_at": resets_at,
        "reason": "" if allowed else f"daily_limit_reached:{tier}:{limit}/{limit}",
    }


def enforce_rate_limit(user: dict[str, Any] | None) -> dict[str, Any]:
    """Like check_rate_limit but raises HTTPException 429 if blocked.

    Returns the rate-limit state on success.
    """
    from fastapi import HTTPException

    state = check_rate_limit(user)
    if not state["allowed"]:
        # 429 with full details in body so frontend can show "X/5 used today"
        raise HTTPException(
            status_code=429,
            detail={
                "error": "daily_limit_reached",
                "message": (f"ครบ {state['limit']} คลิป/วันแล้ว — สมัครสมาชิกเพื่อใช้งานไม่จำกัด "
                            f"(Daily limit reached: {state['used']}/{state['limit']}. "
                            f"Sign up for unlimited.)"),
                "tier": state["tier"],
                "tier_label": state["tier_label"],
                "limit": state["limit"],
                "used": state["used"],
                "remaining": state["remaining"],
                "resets_at": state["resets_at"],
            },
            headers={
                "X-RateLimit-Limit": str(state["limit"]),
                "X-RateLimit-Used": str(state["used"]),
                "X-RateLimit-Remaining": str(state["remaining"]),
                "X-RateLimit-Reset": state["resets_at"],
                "X-RateLimit-Tier": state["tier"],
            },
        )
    return state
