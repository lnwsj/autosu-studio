"""Feature flags & plan gating (B2).

Single source of truth for what features each plan unlocks.
Used by:
- `require_feature(flag)` FastAPI dependency → 403 if user lacks feature
- Middleware → injects request.state.user_plan + request.state.features
- Frontend → /api/billing/features endpoint returns current user's flags

Design principles:
- Admins get every feature (override)
- Pro > Free (additive)
- Adding a new feature: add to `Feature` enum + `_FLAG_REQUIREMENTS` dict only
- Removing/changing a feature: also update tests in tests/unit/test_feature_flags.py
"""
from __future__ import annotations

from enum import Enum
from typing import Any


class Feature(str, Enum):
    """All gated features in AutoSu Studio.

    Naming convention: CATEGORY_ACTION
    e.g. EXPORT_4K, BATCH_RENDER, CUSTOM_FONTS
    """

    # Output quality
    EXPORT_4K = "export_4k"             # 4K resolution (vs 1080p max for free)
    EXPORT_HIGH_BITRATE = "export_high_bitrate"  # > 8Mbps (vs 4Mbps free)
    PRIORITY_QUEUE = "priority_queue"   # Skip GPU queue, render first

    # Volume
    UNLIMITED_CLIPS = "unlimited_clips"  # No daily clip limit
    BATCH_RENDER = "batch_render"       # Submit >5 clips at once

    # Templates
    PREMIUM_TEMPLATES = "premium_templates"  # 21 → 50+ templates
    CUSTOM_FONTS = "custom_fonts"        # Upload your own .ttf

    # Features
    AI_STYLE_MATCH = "ai_style_match"   # C1: Vision-based template picker
    AUTO_TRANSLATE = "auto_translate"   # C2: Bilingual subtitles
    WEBHOOKS = "webhooks"               # C8: Zapier webhooks

    # Analytics
    ADVANCED_ANALYTICS = "advanced_analytics"  # Charts + history beyond 7d


# Map feature → minimum plan required
_FLAG_REQUIREMENTS: dict[Feature, str] = {
    # Free
    Feature.EXPORT_HIGH_BITRATE: "free",  # free already has 8Mbps, this is the floor
    # Pro
    Feature.EXPORT_4K: "pro",
    Feature.PRIORITY_QUEUE: "pro",
    Feature.UNLIMITED_CLIPS: "pro",
    Feature.BATCH_RENDER: "pro",
    Feature.PREMIUM_TEMPLATES: "pro",
    Feature.CUSTOM_FONTS: "pro",
    Feature.AI_STYLE_MATCH: "pro",
    Feature.AUTO_TRANSLATE: "pro",
    Feature.WEBHOOKS: "pro",
    Feature.ADVANCED_ANALYTICS: "pro",
}

# Plans ranked from lowest to highest
_PLAN_RANK: dict[str, int] = {
    "free": 0,
    "pro": 1,
}


def _plan_rank(plan: str) -> int:
    """Return numeric rank of a plan. Unknown plans get -1 (lower than free)."""
    return _PLAN_RANK.get(str(plan or "").lower(), -1)


def has_feature(user: dict[str, Any] | None, feature: Feature) -> bool:
    """Check if a user has access to a feature.

    Rules:
    - None user → False (must be authenticated)
    - Admin role → True (override everything)
    - Otherwise → check plan meets requirement

    Args:
        user: User dict from auth (must have 'role' and 'plan' keys)
        feature: Feature to check

    Returns:
        True if user can access feature, False otherwise
    """
    if not user:
        return False
    # Admins get everything
    if str(user.get("role", "")).lower() == "admin":
        return True
    # Check plan rank
    user_plan = str(user.get("plan", "free")).lower()
    required_plan = _FLAG_REQUIREMENTS.get(feature, "free")
    return _plan_rank(user_plan) >= _plan_rank(required_plan)


def get_user_features(user: dict[str, Any] | None) -> dict[str, bool]:
    """Return all features with True/False for the given user.

    Used by /api/billing/features endpoint to tell the frontend what to enable.
    """
    return {f.value: has_feature(user, f) for f in Feature}


def get_plan_for_feature(feature: Feature) -> str:
    """Return the minimum plan required for a feature.

    Used by UI to show 'Upgrade to Pro' badges.
    """
    return _FLAG_REQUIREMENTS.get(feature, "free")


def can_upgrade_to(user: dict[str, Any] | None, target_plan: str) -> tuple[bool, str]:
    """Check if a user can be upgraded to a given plan.

    Returns (ok, reason). Reasons:
    - "ok" — allowed
    - "no_user" — must be authenticated
    - "unknown_plan" — target plan not recognized
    - "downgrade" — target is lower rank (use customer portal instead)
    - "admin_locked" — admin users can't be downgraded
    """
    if not user:
        return False, "no_user"
    target = str(target_plan or "").lower()
    if target not in _PLAN_RANK:
        return False, "unknown_plan"
    if str(user.get("role", "")).lower() == "admin":
        # Admin can be pro but can't go back to free (would lose admin tools)
        if _plan_rank(target) < _plan_rank("free"):
            return False, "admin_locked"
        return True, "ok"
    current = str(user.get("plan", "free")).lower()
    if _plan_rank(target) < _plan_rank(current):
        return False, "downgrade"
    return True, "ok"
