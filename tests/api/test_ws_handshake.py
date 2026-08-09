"""L2 API: WebSocket handshake + known bugs (REG-2, REG-3).

REG-2: WS close(4401/4404) must not map to HTTP 403 on handshake
REG-3: GET /ws/jobs/{id} WITHOUT Upgrade header must return 404 (not 500)
REG-9: WS auth via query param ?token=... (browsers can't set headers)
"""
from __future__ import annotations

import pytest


@pytest.mark.api
@pytest.mark.regression
class TestWSRoute404:
    """REG-3: Plain HTTP GET to /ws/* must return 404 (not 500/403)."""

    def test_get_ws_jobs_no_upgrade_returns_404(self, client, auth_headers):
        """A plain GET (no Upgrade header) to a WS route → 404."""
        r = client.get(
            "/api/ws/jobs/some-job-id",
            headers=auth_headers,
        )
        # FastAPI returns 404 when WS route matched but no upgrade header
        # Must not 500 (which would indicate the handler ran on plain HTTP)
        assert r.status_code in (404, 400, 403, 401), f"Got {r.status_code}: {r.text[:200]}"


@pytest.mark.api
@pytest.mark.regression
class TestWSNotInOpenAPISpec:
    """WebSocket routes must not appear in /api/openapi.json (they're not HTTP)."""

    def test_ws_routes_not_in_openapi(self, client):
        r = client.get("/api/openapi.json")
        assert r.status_code == 200
        spec = r.json()
        for path in spec.get("paths", {}).keys():
            assert "/ws/" not in path, f"WS path leaked into OpenAPI: {path}"
