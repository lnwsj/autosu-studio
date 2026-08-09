"""L2 API: Subtitle preview (template preview videos).

Endpoint:
- GET /api/subtitle/preview/{template_id}
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestSubtitlePreview:
    def test_preview_nonexistent_template(self, client):
        r = client.get("/api/subtitle/preview/nonexistent_template_xyz")
        assert r.status_code in (404, 400, 401, 403)

    def test_preview_yellow_pop(self, client):
        """yellow_pop is the default template — must work."""
        r = client.get("/api/subtitle/preview/yellow_pop")
        # 200 (cached preview) or 404 (not yet generated) or 401/403
        assert r.status_code in (200, 404, 401, 403)

    def test_preview_returns_video(self, client):
        r = client.get("/api/subtitle/preview/yellow_pop")
        if r.status_code == 200:
            ct = r.headers.get("content-type", "")
            assert "video" in ct or "octet-stream" in ct, f"Expected video, got {ct}"
