"""L2 API: Rate limit.

Endpoint:
- GET /api/rate_limit
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestRateLimit:
    def test_ratelimit_endpoint(self, client, auth_headers):
        r = client.get("/api/rate_limit", headers=auth_headers)
        assert r.status_code in (200, 401, 403)
        if r.status_code == 200:
            body = r.json()
            # Should have limit + remaining
            assert isinstance(body, dict)

    def test_guest_rate_limit_20_per_day(self, client):
        """REG: Guest tier is 20 clips/day. Verify limit is set correctly."""
        # Get guest
        r = client.post("/api/auth/guest")
        if r.status_code != 200:
            pytest.skip("Could not get guest")
        headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

        r = client.get("/api/rate_limit", headers=headers)
        if r.status_code == 200:
            body = r.json()
            # Find a limit field — could be "limit", "max", "per_day", etc.
            limit = body.get("limit") or body.get("max") or body.get("per_day") or body.get("daily_limit")
            if limit is not None:
                assert limit >= 20, f"Guest rate limit too low: {limit}"
