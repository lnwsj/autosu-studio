"""L1 unit tests for feature flag logic (B2).

Tests:
- has_feature for free / pro / admin users
- has_feature returns False for None user
- get_user_features returns all features
- get_plan_for_feature returns the minimum plan
- can_upgrade_to validates transitions
- Admin role overrides plan
- Plan ranking (free < pro)
- Adding a new feature requires only Feature enum + _FLAG_REQUIREMENTS
"""
from __future__ import annotations

import pytest

from app.services.feature_flags import (
    Feature,
    can_upgrade_to,
    get_plan_for_feature,
    get_user_features,
    has_feature,
)


# ---------------------------------------------------------------------------
# Test fixtures
# ---------------------------------------------------------------------------
FREE_USER = {"id": 1, "email": "f@x.com", "role": "user", "plan": "free", "status": "active"}
PRO_USER = {"id": 2, "email": "p@x.com", "role": "user", "plan": "pro", "status": "active"}
ADMIN_USER = {"id": 3, "email": "a@x.com", "role": "admin", "plan": "free", "status": "active"}
GUEST_USER = {"id": 4, "email": "g@x.com", "role": "guest", "plan": "free", "status": "active"}


# ---------------------------------------------------------------------------
# has_feature
# ---------------------------------------------------------------------------
class TestHasFeature:
    """Verify has_feature rules."""

    def test_none_user_gets_no_features(self):
        assert has_feature(None, Feature.EXPORT_4K) is False

    def test_empty_dict_gets_no_features(self):
        assert has_feature({}, Feature.EXPORT_4K) is False

    def test_free_user_lacks_pro_features(self):
        assert has_feature(FREE_USER, Feature.EXPORT_4K) is False
        assert has_feature(FREE_USER, Feature.UNLIMITED_CLIPS) is False
        assert has_feature(FREE_USER, Feature.AI_STYLE_MATCH) is False

    def test_pro_user_has_pro_features(self):
        assert has_feature(PRO_USER, Feature.EXPORT_4K) is True
        assert has_feature(PRO_USER, Feature.UNLIMITED_CLIPS) is True
        assert has_feature(PRO_USER, Feature.AI_STYLE_MATCH) is True
        assert has_feature(PRO_USER, Feature.WEBHOOKS) is True

    def test_admin_overrides_plan(self):
        # Even with plan=free, admin gets everything
        assert has_feature(ADMIN_USER, Feature.EXPORT_4K) is True
        assert has_feature(ADMIN_USER, Feature.UNLIMITED_CLIPS) is True
        assert has_feature(ADMIN_USER, Feature.AI_STYLE_MATCH) is True

    def test_guest_user_gets_free_tier(self):
        # Guests are free-tier users
        assert has_feature(GUEST_USER, Feature.EXPORT_4K) is False

    def test_case_insensitive_plan_match(self):
        # Plan values might be stored with different cases
        upper_pro = {**PRO_USER, "plan": "PRO"}
        assert has_feature(upper_pro, Feature.EXPORT_4K) is True

    def test_case_insensitive_role_match(self):
        upper_admin = {**ADMIN_USER, "role": "ADMIN"}
        assert has_feature(upper_admin, Feature.EXPORT_4K) is True

    def test_unknown_plan_is_lower_than_free(self):
        # If plan is "enterprise" or unknown, treat as below free
        weird_user = {**FREE_USER, "plan": "weird"}
        # "weird" is unknown → rank=-1, so no pro features
        assert has_feature(weird_user, Feature.EXPORT_4K) is False
        # But unknown plans should still be "valid" for free features
        # (depends on requirement — if req is "free" and user plan rank < 0, fails)
        # In our case EXPORT_HIGH_BITRATE requires "free" (rank 0), so weird user fails
        assert has_feature(weird_user, Feature.EXPORT_HIGH_BITRATE) is False


# ---------------------------------------------------------------------------
# get_user_features
# ---------------------------------------------------------------------------
class TestGetUserFeatures:
    """Verify get_user_features returns all features."""

    def test_returns_all_features(self):
        features = get_user_features(FREE_USER)
        # Should have an entry for every Feature enum value
        assert len(features) == len(Feature)
        for f in Feature:
            assert f.value in features

    def test_free_user_unlocks_only_free_features(self):
        features = get_user_features(FREE_USER)
        # Only EXPORT_HIGH_BITRATE is set to "free" in our requirements
        unlocked = [k for k, v in features.items() if v]
        assert unlocked == ["export_high_bitrate"]

    def test_pro_user_unlocks_all(self):
        features = get_user_features(PRO_USER)
        unlocked = [k for k, v in features.items() if v]
        assert len(unlocked) == len(Feature)

    def test_admin_user_unlocks_all(self):
        features = get_user_features(ADMIN_USER)
        unlocked = [k for k, v in features.items() if v]
        assert len(unlocked) == len(Feature)

    def test_none_user_gets_no_features(self):
        features = get_user_features(None)
        for v in features.values():
            assert v is False


# ---------------------------------------------------------------------------
# get_plan_for_feature
# ---------------------------------------------------------------------------
class TestGetPlanForFeature:
    """Verify get_plan_for_feature returns the minimum required plan."""

    def test_export_4k_requires_pro(self):
        assert get_plan_for_feature(Feature.EXPORT_4K) == "pro"

    def test_export_high_bitrate_is_free(self):
        assert get_plan_for_feature(Feature.EXPORT_HIGH_BITRATE) == "free"

    def test_ai_features_require_pro(self):
        assert get_plan_for_feature(Feature.AI_STYLE_MATCH) == "pro"
        assert get_plan_for_feature(Feature.AUTO_TRANSLATE) == "pro"

    def test_webhooks_requires_pro(self):
        assert get_plan_for_feature(Feature.WEBHOOKS) == "pro"


# ---------------------------------------------------------------------------
# can_upgrade_to
# ---------------------------------------------------------------------------
class TestCanUpgradeTo:
    """Verify upgrade validation rules."""

    def test_none_user_cannot_upgrade(self):
        ok, reason = can_upgrade_to(None, "pro")
        assert ok is False
        assert reason == "no_user"

    def test_unknown_plan_rejected(self):
        ok, reason = can_upgrade_to(FREE_USER, "enterprise")
        assert ok is False
        assert reason == "unknown_plan"

    def test_free_to_pro_allowed(self):
        ok, reason = can_upgrade_to(FREE_USER, "pro")
        assert ok is True
        assert reason == "ok"

    def test_pro_to_free_blocked(self):
        ok, reason = can_upgrade_to(PRO_USER, "free")
        assert ok is False
        assert reason == "downgrade"

    def test_admin_to_pro_allowed(self):
        # Admin can be assigned to any plan
        ok, reason = can_upgrade_to(ADMIN_USER, "pro")
        assert ok is True
        assert reason == "ok"

    def test_admin_to_free_allowed(self):
        # Admin can be set to "free" plan (still admin role)
        ok, reason = can_upgrade_to(ADMIN_USER, "free")
        assert ok is True
        assert reason == "ok"

    def test_same_plan_allowed(self):
        # pro → pro should be a no-op but allowed
        ok, reason = can_upgrade_to(PRO_USER, "pro")
        assert ok is True
        assert reason == "ok"

    def test_case_insensitive_target_plan(self):
        ok, reason = can_upgrade_to(FREE_USER, "PRO")
        assert ok is True
        assert reason == "ok"


# ---------------------------------------------------------------------------
# Adding a new feature
# ---------------------------------------------------------------------------
class TestExtensibility:
    """Verify the design supports adding new features without breaking."""

    def test_every_feature_has_a_requirement(self):
        """Every Feature enum value should have a requirement (or default to 'free')."""
        for f in Feature:
            plan = get_plan_for_feature(f)
            assert plan in ("free", "pro"), (
                f"Feature {f.value} has unexpected plan requirement: {plan}"
            )

    def test_feature_values_are_unique(self):
        values = [f.value for f in Feature]
        assert len(values) == len(set(values)), f"Duplicate feature values: {values}"

    def test_all_feature_values_are_snake_case(self):
        import re
        for f in Feature:
            assert re.match(r"^[a-z][a-z0-9_]*$", f.value), (
                f"Feature value not snake_case: {f.value}"
            )


# ---------------------------------------------------------------------------
# Documented behaviors (real-world quirks)
# ---------------------------------------------------------------------------
class TestDocumentedBehaviors:
    """Behaviors future devs should know about."""

    def test_admin_role_always_wins_over_plan(self):
        # An admin with plan=free still gets pro features
        # This is INTENTIONAL — admins are superusers, plan doesn't matter
        weird = {"id": 9, "role": "admin", "plan": "free"}
        assert has_feature(weird, Feature.EXPORT_4K) is True
        # can_upgrade_to still validates (admin can be assigned to any plan)
        ok, _ = can_upgrade_to(weird, "pro")
        assert ok is True

    def test_pro_plan_does_not_demote_admin_role(self):
        # Setting plan=pro on an admin doesn't change their role
        # Role and plan are independent axes
        admin = {"id": 9, "role": "admin", "plan": "pro"}
        assert has_feature(admin, Feature.EXPORT_4K) is True  # admin override

    def test_user_with_status_suspended_still_has_features(self):
        # We don't check user.status — auth/ratelimit should handle that
        # Feature flags are about plan, not account status
        suspended = {**PRO_USER, "status": "suspended"}
        assert has_feature(suspended, Feature.EXPORT_4K) is True
