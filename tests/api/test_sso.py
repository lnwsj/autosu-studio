"""L2 API tests for /api/sso/* endpoints."""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestSSOEndpoints:
    """SSO integration tests."""

    def test_sso_status(self, client):
        """SSO status endpoint should be public and return config."""
        r = client.get("/api/sso/status")
        assert r.status_code == 200
        data = r.json()
        assert data["enabled"] is True
        assert "client_id" in data
        assert "authorize_url" in data

    def test_sso_login_redirects(self, client):
        """SSO login should redirect (302) to authorize URL."""
        # Don't follow redirects
        r = client.get("/api/sso/login", follow_redirects=False)
        assert r.status_code in (302, 307, 308)
        # Location should be authorize URL
        loc = r.headers.get("location", "")
        assert "oauth" in loc.lower() or "authorize" in loc.lower()

    def test_sso_callback_missing_code(self, client):
        """Callback without code should return 422 (Pydantic validation)."""
        r = client.get("/api/sso/callback")
        assert r.status_code in (400, 422)

    def test_sso_callback_invalid_code(self, client):
        """Callback with invalid code should fail gracefully."""
        r = client.get(
            "/api/sso/callback",
            params={"code": "invalid_code_test_12345", "state": "test"},
            follow_redirects=False,
        )
        # Could be 400, 500, or 502 — all OK as long as not 200
        assert r.status_code in (400, 500, 502)


@pytest.mark.api
class TestSSOStructure:
    """Verify SSO module structure is correct."""

    def test_sso_router_exists(self):
        from app.routers.sso import router
        assert router is not None
        routes = [r.path for r in router.routes]
        assert "/api/sso/login" in routes
        assert "/api/sso/callback" in routes
        assert "/api/sso/status" in routes

    def test_sso_config_function(self):
        from app.routers.sso import _get_sso_config
        cfg = _get_sso_config()
        assert "client_id" in cfg
        assert "client_secret" in cfg
        assert "authorize_url" in cfg
        assert "token_url" in cfg
        assert "userinfo_url" in cfg
        assert "redirect_uri" in cfg

    def test_sso_config_client_id(self):
        from app.routers.sso import _get_sso_config
        cfg = _get_sso_config()
        assert cfg["client_id"] == "autosu-free"
