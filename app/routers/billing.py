"""Billing + feature flag endpoints (B2 foundation for B1 Stripe).

Endpoints:
- GET  /api/billing/features — return all features + access for current user
- GET  /api/billing/plan     — return current plan + limits
- POST /api/billing/upgrade  — change plan (dev/stub endpoint, B1 wires Stripe)

Used by:
- Frontend `/settings` page → show user's plan + features
- Frontend `/new` page → show "Upgrade to Pro" badges
- B1 Stripe webhook → POST /api/billing/upgrade after successful payment
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..deps import get_current_user
from ..services.feature_flags import (
    Feature,
    can_upgrade_to,
    get_plan_for_feature,
    get_user_features,
    has_feature,
)

router = APIRouter(prefix="/api/billing")


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class FeatureInfo(BaseModel):
    """Single feature with access status."""
    name: str
    description: str
    required_plan: str
    enabled: bool


class FeaturesResponse(BaseModel):
    plan: str
    role: str
    features: dict[str, bool]
    feature_list: list[FeatureInfo]


class PlanInfo(BaseModel):
    plan: str
    role: str
    rate_limit_per_day: int
    max_resolution: str
    max_bitrate_mbps: int
    features_unlocked: int
    features_total: int


class UpgradeRequest(BaseModel):
    plan: str = Field(..., description="Target plan: 'free' or 'pro'")
    reason: str | None = Field(
        default=None, description="Optional reason (e.g. 'stripe_sub_xxx')"
    )


class UpgradeResponse(BaseModel):
    success: bool
    previous_plan: str
    new_plan: str
    message: str


# ---------------------------------------------------------------------------
# Feature descriptions (for the UI)
# ---------------------------------------------------------------------------
_FEATURE_DESCRIPTIONS: dict[Feature, str] = {
    Feature.EXPORT_4K: "Render สูงสุด 4K (3840×2160)",
    Feature.EXPORT_HIGH_BITRATE: "Bitrate สูง (> 8 Mbps)",
    Feature.PRIORITY_QUEUE: "ข้ามคิว GPU ประมวลผลก่อน",
    Feature.UNLIMITED_CLIPS: "ไม่จำกัดจำนวน clips ต่อวัน",
    Feature.BATCH_RENDER: "Submit หลาย clips พร้อมกัน (>5)",
    Feature.PREMIUM_TEMPLATES: "Premium templates (50+ designs)",
    Feature.CUSTOM_FONTS: "อัปโหลด font ของคุณเอง (.ttf)",
    Feature.AI_STYLE_MATCH: "AI แนะนำ template ตามสไตล์วิดีโอ",
    Feature.AUTO_TRANSLATE: "แปล subtitles อัตโนมัติ (TH/EN/อื่นๆ)",
    Feature.WEBHOOKS: "ส่ง webhook ไป Zapier/Make เมื่อ job เสร็จ",
    Feature.ADVANCED_ANALYTICS: "Charts + ประวัติยาวนานกว่า 7 วัน",
}


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.get("/features", response_model=FeaturesResponse)
def get_features(
    user: Annotated[dict, Depends(get_current_user)],
) -> FeaturesResponse:
    """Return all features with access status for the current user.

    Frontend uses this to enable/disable UI elements and show "Upgrade" badges.
    """
    plan = str(user.get("plan", "free")).lower()
    role = str(user.get("role", "user")).lower()
    features_map = get_user_features(user)

    feature_list = [
        FeatureInfo(
            name=f.value,
            description=_FEATURE_DESCRIPTIONS.get(f, f.value),
            required_plan=get_plan_for_feature(f),
            enabled=features_map.get(f.value, False),
        )
        for f in Feature
    ]

    unlocked = sum(1 for v in features_map.values() if v)

    return FeaturesResponse(
        plan="admin" if role == "admin" else plan,
        role=role,
        features=features_map,
        feature_list=feature_list,
    )


@router.get("/plan", response_model=PlanInfo)
def get_plan(
    user: Annotated[dict, Depends(get_current_user)],
) -> PlanInfo:
    """Return current plan + limits.

    `rate_limit_per_day` is -1 for unlimited.
    """
    from ..services.ratelimit_service import get_user_tier, get_limit
    tier = get_user_tier(user)
    limit = get_limit(tier)

    plan = str(user.get("plan", "free")).lower()
    role = str(user.get("role", "user")).lower()
    features_map = get_user_features(user)
    unlocked = sum(1 for v in features_map.values() if v)

    # Plan-specific limits
    if plan == "pro" or role == "admin":
        max_res = "3840×2160 (4K)"
        max_bitrate = 50
    else:
        max_res = "1920×1080 (FHD)"
        max_bitrate = 8

    return PlanInfo(
        plan="admin" if role == "admin" else plan,
        role=role,
        rate_limit_per_day=limit,
        max_resolution=max_res,
        max_bitrate_mbps=max_bitrate,
        features_unlocked=unlocked,
        features_total=len(Feature),
    )


@router.post("/upgrade", response_model=UpgradeResponse)
def upgrade_plan(
    payload: UpgradeRequest,
    user: Annotated[dict, Depends(get_current_user)],
) -> UpgradeResponse:
    """Change user's plan.

    B2 stub: directly updates the user record. Will be replaced by B1 (Stripe)
    where this endpoint is called from the Stripe webhook after payment.

    For now, the endpoint:
    - Validates the upgrade is allowed (no downgrades, admin safety)
    - Updates the user.plan in the DB
    - Returns the new plan
    """
    ok, reason = can_upgrade_to(user, payload.plan)
    if not ok:
        raise HTTPException(
            status_code=400,
            detail={
                "code": reason,
                "message": {
                    "no_user": "must be authenticated",
                    "unknown_plan": f"unknown plan: {payload.plan!r}",
                    "downgrade": "use the customer portal to downgrade",
                    "admin_locked": "admin users cannot be downgraded",
                }.get(reason, reason),
            },
        )

    previous_plan = str(user.get("plan", "free")).lower()
    new_plan = str(payload.plan).lower()

    # Update in DB
    from ..db import get_connection
    conn = get_connection()
    conn.execute(
        "UPDATE users SET plan = ? WHERE id = ?",
        (new_plan, int(user["id"])),
    )
    conn.commit()

    return UpgradeResponse(
        success=True,
        previous_plan=previous_plan,
        new_plan=new_plan,
        message=(
            f"Upgraded from {previous_plan} to {new_plan}. "
            f"Reason: {payload.reason or 'manual'}"
        ),
    )


# ---------------------------------------------------------------------------
# Helper dependency (for other routers to gate features)
# ---------------------------------------------------------------------------
def get_user_plan(user: Annotated[dict, Depends(get_current_user)]) -> str:
    """Return the plan name for the current user. 'admin' overrides 'pro'/'free'.

    Use this dependency to inject the plan string into endpoints.
    """
    if str(user.get("role", "")).lower() == "admin":
        return "admin"
    return str(user.get("plan", "free")).lower()


def get_user_features_dict(
    user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, bool]:
    """Return all features with access status for the current user.

    Reuses the user dict from get_current_user — no extra DB hit.
    """
    return get_user_features(user)


def require_feature(feature: Feature):
    """FastAPI dependency factory: 403 if user lacks feature.

    Usage:
        @router.post("/export-4k")
        def export_4k(user = Depends(require_feature(Feature.EXPORT_4K))):
            ...
    """
    def _checker(
        request: Request,
        user: Annotated[dict, Depends(get_current_user)],
    ) -> dict:
        if not has_feature(user, feature):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "feature_required",
                    "feature": feature.value,
                    "required_plan": get_plan_for_feature(feature),
                    "current_plan": str(user.get("plan", "free")).lower(),
                    "message": (
                        f"Feature '{feature.value}' requires "
                        f"'{get_plan_for_feature(feature)}' plan"
                    ),
                },
            )
        return user
    return _checker
