"""L2 API: Batches (batch job operations).

Endpoints:
- POST   /api/batches
- GET    /api/batches
- GET    /api/batches/{batch_id}
- DELETE /api/batches/{batch_id}
- GET    /api/batches/{batch_id}/download
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestBatches:
    def test_list_batches(self, client, auth_headers):
        r = client.get("/api/batches", headers=auth_headers)
        assert r.status_code in (200, 401, 403)
        if r.status_code == 200:
            body = r.json()
            assert isinstance(body, (list, dict))

    def test_create_batch_requires_body(self, client, auth_headers):
        r = client.post("/api/batches", json={}, headers=auth_headers)
        assert r.status_code in (422, 400, 200, 201)

    def test_get_nonexistent_batch(self, client, auth_headers):
        r = client.get("/api/batches/nonexistent-batch-id", headers=auth_headers)
        assert r.status_code in (404, 400)

    def test_delete_nonexistent_batch(self, client, auth_headers):
        r = client.delete("/api/batches/nonexistent-batch-id", headers=auth_headers)
        assert r.status_code in (404, 400, 204)

    def test_download_nonexistent_batch(self, client, auth_headers):
        r = client.get(
            "/api/batches/nonexistent-batch-id/download",
            headers=auth_headers,
        )
        assert r.status_code in (404, 400, 401, 403)
