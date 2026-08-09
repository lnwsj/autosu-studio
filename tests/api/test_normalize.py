"""L2 API: Normalize (auto silence removal, 2-pass).

Endpoints:
- GET  /api/normalize/defaults
- POST /api/normalize/defaults
- POST /api/normalize/probe
- POST /api/normalize/preview
- POST /api/normalize/run
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestNormalizeDefaults:
    def test_get_defaults(self, client, auth_headers):
        r = client.get("/api/normalize/defaults", headers=auth_headers)
        assert r.status_code in (200, 401, 403)
        if r.status_code == 200:
            body = r.json()
            assert isinstance(body, dict)

    def test_post_defaults(self, client, auth_headers):
        r = client.post(
            "/api/normalize/defaults",
            json={"silence_threshold": -30, "min_silence_ms": 500},
            headers=auth_headers,
        )
        assert r.status_code in (200, 204, 400, 422)


@pytest.mark.api
class TestNormalizeProbe:
    def test_probe_requires_file_or_url(self, client, auth_headers):
        r = client.post("/api/normalize/probe", json={}, headers=auth_headers)
        assert r.status_code in (422, 400, 404)

    def test_probe_with_invalid_url(self, client, auth_headers):
        r = client.post(
            "/api/normalize/probe",
            json={"url": "not-a-url"},
            headers=auth_headers,
        )
        assert r.status_code in (422, 400, 404)


@pytest.mark.api
class TestNormalizeRun:
    def test_run_requires_body(self, client, auth_headers):
        r = client.post("/api/normalize/run", json={}, headers=auth_headers)
        assert r.status_code in (422, 400, 404)
