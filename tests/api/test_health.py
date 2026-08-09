"""L2 API: Health, version, stats endpoints.

Endpoints:
- GET /healthz → {"ok": true, "version": ..., "db_ok": ...}
- GET /version
- GET /api/stats
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestHealthz:
    def test_healthz_returns_200(self, client):
        r = client.get("/healthz")
        assert r.status_code == 200

    def test_healthz_body_shape(self, client):
        r = client.get("/healthz")
        body = r.json()
        assert "ok" in body
        assert body["ok"] is True
        assert "version" in body
        assert "ts" in body

    def test_healthz_db_ok(self, client):
        """Health must report DB status (REG for prod monitoring)."""
        r = client.get("/healthz")
        body = r.json()
        assert "db_ok" in body
        # db_ok can be True (DB reachable) or False (DB down — still 200 but flagged)


@pytest.mark.api
class TestVersion:
    def test_version_returns_200(self, client):
        r = client.get("/version")
        assert r.status_code == 200

    def test_version_body_has_version_field(self, client):
        r = client.get("/version")
        body = r.json()
        assert "version" in body or "app" in body


@pytest.mark.api
class TestStats:
    def test_stats_returns_200(self, client):
        r = client.get("/api/stats")
        # May be 200 public or 401 if protected
        assert r.status_code in (200, 401)
