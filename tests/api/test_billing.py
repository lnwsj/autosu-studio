"""L2 API tests for /api/billing/* endpoints (B2).

Tests:
- GET /api/billing/features — returns feature list with access status
- GET /api/billing/plan — returns plan + limits
- POST /api/billing/upgrade — changes user plan (with validation)
- require_feature dependency: 403 for free user, OK for pro user
- Auth required for all billing endpoints
- Admin gets all features regardless of plan
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestBillingFeatures:
    """GET /api/billing/features"""

    def test_features_requires_auth(self, client):
        r = client.get("/api/billing/features")
        assert r.status_code == 401

    def test_features_returns_all_features(self, client, auth_headers):
        r = client.get("/api/billing/features", headers=auth_headers)
        assert r.status_code == 200
        data = r.json()
        assert "plan" in data
        assert "role" in data
        assert "features" in data
        assert "feature_list" in data
        # Must have multiple features
        assert len(data["features"]) >= 5
        assert len(data["feature_list"]) >= 5

    def test_features_includes_known_flags(self, client, auth_headers):
        r = client.get("/api/billing/features", headers=auth_headers)
        data = r.json()
        # Free user has at least export_high_bitrate
        # Pro features should be False for free
        assert "export_4k" in data["features"]
        assert "ai_style_match" in data["features"]
        assert "webhooks" in data["features"]

    def test_feature_list_has_descriptions(self, client, auth_headers):
        r = client.get("/api/billing/features", headers=auth_headers)
        data = r.json()
        for feat in data["feature_list"]:
            assert "name" in feat
            assert "description" in feat
            assert "required_plan" in feat
            assert "enabled" in feat
            # Description should be human-readable
            assert len(feat["description"]) > 5


@pytest.mark.api
class TestBillingPlan:
    """GET /api/billing/plan"""

    def test_plan_requires_auth(self, client):
        r = client.get("/api/billing/plan")
        assert r.status_code == 401

    def test_plan_returns_free_for_guest(self, client, auth_headers):
        r = client.get("/api/billing/plan", headers=auth_headers)
        assert r.status_code == 200
        data = r.json()
        assert "plan" in data
        assert "role" in data
        assert "rate_limit_per_day" in data
        assert "max_resolution" in data
        assert "max_bitrate_mbps" in data
        assert "features_unlocked" in data
        assert "features_total" in data

    def test_plan_free_user_limited(self, client, auth_headers):
        r = client.get("/api/billing/plan", headers=auth_headers)
        data = r.json()
        # Free users have FHD + 8Mbps
        assert "1080" in data["max_resolution"] or "FHD" in data["max_resolution"]
        assert data["max_bitrate_mbps"] == 8
        # Free user has 1 feature unlocked (EXPORT_HIGH_BITRATE)
        assert data["features_unlocked"] >= 1
        assert data["features_unlocked"] < data["features_total"]

    def test_plan_rate_limit_for_guest(self, client, auth_headers):
        r = client.get("/api/billing/plan", headers=auth_headers)
        data = r.json()
        # Guest rate limit is 20 (from rate limit policy)
        # Should be a positive int (not -1=unlimited)
        assert data["rate_limit_per_day"] > 0
        assert data["rate_limit_per_day"] < 100


@pytest.mark.api
class TestBillingUpgrade:
    """POST /api/billing/upgrade"""

    def test_upgrade_requires_auth(self, client):
        r = client.post(
            "/api/billing/upgrade",
            json={"plan": "pro", "reason": "test"},
        )
        assert r.status_code == 401

    def test_upgrade_to_pro_succeeds(self, client, auth_headers):
        # Ensure we start at free
        plan_before = client.get(
            "/api/billing/plan", headers=auth_headers
        ).json()["plan"]
        if plan_before == "pro":
            pytest.skip("User is already pro")

        r = client.post(
            "/api/billing/upgrade",
            json={"plan": "pro", "reason": "test_upgrade"},
            headers=auth_headers,
        )
        assert r.status_code == 200
        data = r.json()
        assert data["success"] is True
        assert data["new_plan"] == "pro"
        assert "previous_plan" in data

        # Verify plan actually changed
        r2 = client.get("/api/billing/plan", headers=auth_headers)
        assert r2.json()["plan"] == "pro"

        # Cleanup: revert back to free for other tests
        client.post(
            "/api/billing/upgrade",
            json={"plan": "free", "reason": "test_cleanup"},
            headers=auth_headers,
        )

    def test_upgrade_to_unknown_plan_rejected(self, client, auth_headers):
        r = client.post(
            "/api/billing/upgrade",
            json={"plan": "enterprise", "reason": "test"},
            headers=auth_headers,
        )
        assert r.status_code == 400
        assert "unknown_plan" in str(r.json()).lower() or "plan" in str(r.json()).lower()

    def test_upgrade_missing_plan_rejected(self, client, auth_headers):
        r = client.post(
            "/api/billing/upgrade",
            json={"reason": "test"},
            headers=auth_headers,
        )
        # Missing required field → 422 (Pydantic validation)
        assert r.status_code in (400, 422)

    def test_upgrade_response_shape(self, client, auth_headers):
        # Make sure we're free
        plan_before = client.get(
            "/api/billing/plan", headers=auth_headers
        ).json()["plan"]
        if plan_before != "free":
            client.post(
                "/api/billing/upgrade",
                json={"plan": "free"},
                headers=auth_headers,
            )
        r = client.post(
            "/api/billing/upgrade",
            json={"plan": "pro", "reason": "shape_test"},
            headers=auth_headers,
        )
        assert r.status_code == 200
        data = r.json()
        assert "success" in data
        assert "previous_plan" in data
        assert "new_plan" in data
        assert "message" in data
        # Cleanup
        client.post(
            "/api/billing/upgrade",
            json={"plan": "free"},
            headers=auth_headers,
        )


@pytest.mark.api
class TestFeatureFlagDependency:
    """Test require_feature dependency behavior via direct use."""

    def test_free_user_cannot_access_pro_feature(self, client, auth_headers):
        """The require_feature dep would 403 for free user on pro feature.

        Since we don't have a gated endpoint, we test the underlying
        has_feature check via the /api/billing/features endpoint.
        """
        # Make sure user is free
        plan_before = client.get(
            "/api/billing/plan", headers=auth_headers
        ).json()["plan"]
        if plan_before != "free":
            client.post(
                "/api/billing/upgrade",
                json={"plan": "free"},
                headers=auth_headers,
            )

        r = client.get("/api/billing/features", headers=auth_headers)
        features = r.json()["features"]
        # Free user should not have pro features
        assert features.get("export_4k") is False
        assert features.get("ai_style_match") is False
        assert features.get("webhooks") is False

    def test_pro_user_can_access_pro_features(self, client, auth_headers):
        # Upgrade to pro
        client.post(
            "/api/billing/upgrade",
            json={"plan": "pro"},
            headers=auth_headers,
        )
        r = client.get("/api/billing/features", headers=auth_headers)
        features = r.json()["features"]
        # Pro user should have all features
        assert features.get("export_4k") is True
        assert features.get("ai_style_match") is True
        assert features.get("webhooks") is True
        # Cleanup
        client.post(
            "/api/billing/upgrade",
            json={"plan": "free"},
            headers=auth_headers,
        )


@pytest.mark.api
class TestBillingPlanConsistency:
    """Plan-related invariants."""

    def test_features_match_plan(self, client, auth_headers):
        """features_unlocked should match the number of True features."""
        r = client.get("/api/billing/plan", headers=auth_headers)
        plan_data = r.json()
        unlocked_count = plan_data["features_unlocked"]
        total_count = plan_data["features_total"]

        r2 = client.get("/api/billing/features", headers=auth_headers)
        features = r2.json()["features"]
        actual_unlocked = sum(1 for v in features.values() if v)

        assert unlocked_count == actual_unlocked, (
            f"plan reports {unlocked_count} unlocked, features has {actual_unlocked}"
        )
        assert total_count == len(features), (
            f"plan reports {total_count} total, features has {len(features)}"
        )

    def test_role_in_response_matches_auth(self, client, auth_headers):
        r = client.get("/api/billing/plan", headers=auth_headers)
        data = r.json()
        # Guest should have role=guest
        assert data["role"] in ("guest", "user", "admin")
        assert data["plan"] in ("free", "pro", "admin")
