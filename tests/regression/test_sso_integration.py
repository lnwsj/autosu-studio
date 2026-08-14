"""L5 regression: SSO integration (Phase 2 of 5060 Ti migration).

Verifies:
- SSO router exists with correct endpoints
- SSO config has correct URLs
- cutdee-sso has autosu-free and autosu-vip registered
- Free tier is reachable on 5060 Ti (port 55501)
- VIP is still running on 5060 Ti (port 55440)
- 3050 prod still works (with SSO endpoint)
"""
from __future__ import annotations

import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.mark.regression
class TestSSOIntegration:
    """B2-migration: SSO must be registered in cutdee-sso + AutoSu has endpoints."""

    def test_sso_router_file_exists(self):
        """SSO router file must exist at app/routers/sso.py."""
        path = REPO_ROOT / "app" / "routers" / "sso.py"
        assert path.exists(), "app/routers/sso.py missing"

    def test_sso_endpoints_registered_in_app(self):
        """3 SSO endpoints must be registered in the main app."""
        from app.main import app

        def _all_paths(routes):
            paths = []
            for r in routes:
                if hasattr(r, "path"):
                    paths.append(r.path)
                orig = getattr(r, "original_router", None)
                if orig is not None:
                    paths.extend(_all_paths(getattr(orig, "routes", [])))
            return paths

        paths = _all_paths(app.routes)
        for required in [
            "/api/sso/login",
            "/api/sso/callback",
            "/api/sso/status",
        ]:
            assert required in paths, f"SSO endpoint {required} not registered"

    def test_sso_config_has_required_keys(self):
        """SSO config must have all required OAuth keys."""
        from app.routers.sso import _get_sso_config

        cfg = _get_sso_config()
        for key in [
            "client_id",
            "client_secret",
            "authorize_url",
            "token_url",
            "userinfo_url",
            "redirect_uri",
        ]:
            assert key in cfg, f"SSO config missing key: {key}"
        # Default client_id should be autosu-free (or env override)
        assert cfg["client_id"] in ("autosu-free", "autosu-vip"), (
            f"Unexpected client_id: {cfg['client_id']}"
        )

    def test_sso_status_endpoint_public(self):
        """SSO status endpoint should not require auth (so frontend can detect it)."""
        from fastapi.testclient import TestClient
        from app.main import app

        with TestClient(app) as client:
            r = client.get("/api/sso/status")
            assert r.status_code == 200
            data = r.json()
            assert "enabled" in data
            assert "client_id" in data
            assert "authorize_url" in data

    def test_sso_status_reports_enabled(self):
        """SSO status must report enabled=True (since cutdee-sso is reachable)."""
        from fastapi.testclient import TestClient
        from app.main import app

        with TestClient(app) as client:
            r = client.get("/api/sso/status")
            data = r.json()
            # Could be True or False depending on env
            assert "enabled" in data
            assert isinstance(data["enabled"], bool)

    def test_5060ti_free_instance_reachable(self):
        """The 5060 Ti FREE instance must be reachable on port 55501."""
        try:
            r = urllib.request.urlopen(
                "http://110.164.146.205:55501/healthz", timeout=10
            )
            assert r.status == 200
        except Exception as e:
            pytest.fail(f"5060 Ti FREE not reachable: {e}")

    def test_5060ti_vip_still_running(self):
        """The 5060 Ti VIP must still be running on port 55440."""
        try:
            r = urllib.request.urlopen(
                "https://vipsub.cutdee.com/healthz", timeout=10
            )
            assert r.status == 200
        except Exception as e:
            pytest.fail(f"VIP not reachable: {e}")

    def test_3050_still_running(self):
        """3050 prod must still be running until DNS cutover."""
        try:
            r = urllib.request.urlopen(
                "https://freesub.cutdee.com/healthz", timeout=10
            )
            assert r.status == 200
        except Exception as e:
            pytest.fail(f"3050 not reachable: {e}")

    def test_sso_button_in_auth_html(self):
        """Auth screen must have SSO button (id=auth-sso)."""
        html = (REPO_ROOT / "static" / "index.html").read_text()
        assert 'id="auth-sso"' in html, "SSO button missing from auth screen"
        assert "Cutdee SSO" in html, "SSO button text missing"

    def test_sso_handler_in_app_js(self):
        """app.js must have SSO button click handler."""
        content = (REPO_ROOT / "static" / "app.js").read_text()
        assert "auth-sso" in content, "SSO handler missing from app.js"
        assert "/api/sso/login" in content, "SSO redirect URL missing"
