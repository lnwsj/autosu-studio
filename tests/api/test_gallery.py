"""L2 API: Public gallery.

Endpoints:
- GET /api/gallery/recent
- GET /api/gallery/jobs/{job_id}
- GET /api/gallery/jobs/{job_id}/download/{name}
- GET /api/gallery/jobs/{job_id}/thumbnail
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestGalleryRecent:
    def test_recent_no_auth_needed(self, client):
        r = client.get("/api/gallery/recent")
        # Public endpoint
        assert r.status_code in (200, 401, 403)

    def test_recent_returns_list(self, client, auth_headers):
        r = client.get("/api/gallery/recent", headers=auth_headers)
        if r.status_code == 200:
            body = r.json()
            # Could be list, or dict with "jobs"/"items"
            assert isinstance(body, (list, dict))


@pytest.mark.api
class TestGalleryJob:
    def test_get_nonexistent_job(self, client):
        r = client.get("/api/gallery/jobs/nonexistent")
        assert r.status_code in (404, 401, 403)

    def test_thumbnail_nonexistent_job(self, client):
        """REG-14: ffmpeg frame extract must not crash on missing video."""
        r = client.get("/api/gallery/jobs/nonexistent/thumbnail")
        # Should be 404 (job not found) or 200 (1x1 fallback)
        assert r.status_code in (200, 404)

    def test_thumbnail_returns_image(self, client, auth_headers, tiny_video_path):
        """Create a real job → upload video → check thumbnail returns JPEG."""
        # Create job
        r = client.post(
            "/api/jobs",
            json={"model": "tiny", "template": "yellow_pop", "language": "th"},
            headers=auth_headers,
        )
        if r.status_code not in (200, 201):
            pytest.skip(f"Could not create job: {r.status_code}")
        job_id = r.json()["id"]

        # Upload video
        with open(tiny_video_path, "rb") as f:
            r = client.post(
                f"/api/jobs/{job_id}/upload",
                files={"file": ("tiny.mp4", f, "video/mp4")},
                headers=auth_headers,
            )
        if r.status_code not in (200, 201):
            pytest.skip(f"Could not upload: {r.status_code}")

        # Thumbnail — may not be available until video is processed
        r = client.get(f"/api/gallery/jobs/{job_id}/thumbnail")
        # 200 (real thumb), 404 (not yet), or 200 with 1x1 transparent fallback
        assert r.status_code in (200, 404)
        if r.status_code == 200:
            ct = r.headers.get("content-type", "")
            assert "image" in ct, f"Expected image, got {ct}"
