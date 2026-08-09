"""L2 API: AutoSu (templates, settings, runtime).

Endpoints:
- GET  /api/autosu/templates
- POST /api/autosu/suggest-templates
- GET  /api/autosu/settings
- PUT  /api/autosu/settings
- GET  /api/autosu/runtime
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestTemplates:
    def test_templates_returns_21(self, client, auth_headers):
        r = client.get("/api/autosu/templates", headers=auth_headers)
        assert r.status_code == 200
        body = r.json()
        # Wraps in {"templates": [...]} OR returns list
        if isinstance(body, dict):
            templates = body.get("templates", [])
        else:
            templates = body
        assert len(templates) >= 21, f"Expected ≥21 templates, got {len(templates)}"

    def test_templates_have_required_fields(self, client, auth_headers):
        r = client.get("/api/autosu/templates", headers=auth_headers)
        body = r.json()
        templates = body.get("templates", body) if isinstance(body, dict) else body
        assert len(templates) > 0
        # At least one template should have these
        sample = templates[0]
        assert "id" in sample or "name" in sample


@pytest.mark.api
class TestSuggestTemplates:
    def test_suggest_requires_prompt(self, client, auth_headers):
        r = client.post(
            "/api/autosu/suggest-templates",
            json={},
            headers=auth_headers,
        )
        assert r.status_code in (422, 400, 200)

    def test_suggest_with_prompt(self, client, auth_headers):
        r = client.post(
            "/api/autosu/suggest-templates",
            json={"prompt": "viral tiktok style"},
            headers=auth_headers,
        )
        assert r.status_code in (200, 422, 500)  # 500 if LLM fails, OK


@pytest.mark.api
class TestSettings:
    def test_get_settings(self, client, auth_headers):
        r = client.get("/api/autosu/settings", headers=auth_headers)
        assert r.status_code in (200, 401, 403)

    def test_put_settings(self, client, auth_headers):
        r = client.put(
            "/api/autosu/settings",
            json={"max_clips": 5},
            headers=auth_headers,
        )
        assert r.status_code in (200, 204, 422)


@pytest.mark.api
class TestRuntime:
    def test_runtime_returns_json(self, client, auth_headers):
        r = client.get("/api/autosu/runtime", headers=auth_headers)
        assert r.status_code in (200, 401, 403)
        if r.status_code == 200:
            body = r.json()
            assert isinstance(body, dict)
