"""L2 API: Preflight (pre-process checks).

Endpoints:
- GET  /api/preflight
- POST /api/preflight/warn
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestPreflight:
    def test_get_preflight(self, client, auth_headers):
        r = client.get("/api/preflight", headers=auth_headers)
        assert r.status_code in (200, 401, 403)
        if r.status_code == 200:
            body = r.json()
            assert isinstance(body, dict)

    def test_warn_endpoint(self, client, auth_headers):
        r = client.post(
            "/api/preflight/warn",
            json={"message": "test warning", "level": "info"},
            headers=auth_headers,
        )
        assert r.status_code in (200, 204, 422)
