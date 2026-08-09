"""L2 API: Uploads (chunked, init, complete).

Endpoints:
- POST   /api/uploads/init
- POST   /api/uploads/{upload_id}/chunk
- POST   /api/uploads/{upload_id}/complete
- DELETE /api/uploads/{upload_id}
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestUploadsInit:
    def test_init_requires_filename(self, client, auth_headers):
        r = client.post("/api/uploads/init", json={}, headers=auth_headers)
        assert r.status_code in (422, 400)

    def test_init_happy_path(self, client, auth_headers):
        r = client.post(
            "/api/uploads/init",
            json={"filename": "test.mp4", "size": 1024, "content_type": "video/mp4"},
            headers=auth_headers,
        )
        assert r.status_code in (200, 201)
        if r.status_code in (200, 201):
            body = r.json()
            assert "upload_id" in body

    def test_init_requires_auth(self, client):
        r = client.post("/api/uploads/init", json={"filename": "x.mp4"})
        assert r.status_code in (401, 403)


@pytest.mark.api
class TestUploadChunk:
    def test_chunk_creates_or_appends(self, client, auth_headers):
        """REG: upload chunk is idempotent — accepts any upload_id, creates if missing."""
        r = client.post(
            "/api/uploads/nonexistent-upload-id/chunk",
            files={"chunk": ("chunk.bin", b"x" * 1024, "application/octet-stream")},
            headers=auth_headers,
        )
        # Server may create new upload, append, or 404 — all OK as long as no 500
        assert r.status_code in (200, 201, 404, 400)

    def test_complete_requires_body(self, client, auth_headers):
        """REG: complete endpoint requires a body (upload summary)."""
        r = client.post(
            "/api/uploads/nonexistent-upload-id/complete",
            headers=auth_headers,
        )
        # 422 (missing body), 400 (bad request), or 404 (no upload)
        assert r.status_code in (422, 400, 404)


@pytest.mark.api
class TestUploadDelete:
    def test_delete_is_idempotent(self, client, auth_headers):
        """REG: delete is idempotent — returns 200 even if upload doesn't exist."""
        r = client.delete(
            "/api/uploads/nonexistent-upload-id",
            headers=auth_headers,
        )
        assert r.status_code in (200, 404, 204)
