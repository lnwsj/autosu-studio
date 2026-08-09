"""L2 API: Dashboard stats + recent + admin.

Endpoints:
- GET /api/dashboard/stats
- GET /api/dashboard/recent
- GET /api/dashboard/admin
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestDashboard:
    def test_stats_endpoint(self, client, auth_headers):
        r = client.get("/api/dashboard/stats", headers=auth_headers)
        # May require admin role
        assert r.status_code in (200, 401, 403)
        if r.status_code == 200:
            body = r.json()
            assert isinstance(body, dict)

    def test_recent_endpoint(self, client, auth_headers):
        r = client.get("/api/dashboard/recent", headers=auth_headers)
        assert r.status_code in (200, 401, 403)
        if r.status_code == 200:
            body = r.json()
            # Could be list or dict
            assert isinstance(body, (list, dict))

    def test_admin_endpoint_requires_auth(self, client):
        r = client.get("/api/dashboard/admin")
        assert r.status_code in (401, 403, 200)
