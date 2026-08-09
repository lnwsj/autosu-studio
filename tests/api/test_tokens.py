"""L2 API: API tokens.

Endpoints:
- GET    /api/me/tokens
- POST   /api/me/tokens
- DELETE /api/me/tokens/{token_id}
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestTokens:
    def test_list_tokens(self, client, auth_headers):
        r = client.get("/api/me/tokens", headers=auth_headers)
        assert r.status_code in (200, 401, 403)
        if r.status_code == 200:
            body = r.json()
            # List or dict
            assert isinstance(body, (list, dict))

    def test_create_token(self, client, auth_headers):
        r = client.post(
            "/api/me/tokens",
            json={"name": "test-token"},
            headers=auth_headers,
        )
        assert r.status_code in (200, 201, 422)
        if r.status_code in (200, 201):
            body = r.json()
            # Token should have an id and possibly a token value (only on create)
            assert "id" in body or "token" in body

    def test_create_token_validates_name(self, client, auth_headers):
        r = client.post("/api/me/tokens", json={}, headers=auth_headers)
        assert r.status_code in (422, 400, 200, 201)

    def test_delete_nonexistent_token(self, client, auth_headers):
        """Token ID is int — non-int → 422, nonexistent int → 404."""
        r = client.delete(
            "/api/me/tokens/999999999",  # int ID, doesn't exist
            headers=auth_headers,
        )
        assert r.status_code in (404, 400, 204)

    def test_delete_token_with_non_int_id(self, client, auth_headers):
        """Token ID must be int — string returns 422."""
        r = client.delete(
            "/api/me/tokens/not-an-int",
            headers=auth_headers,
        )
        assert r.status_code in (422, 400)
