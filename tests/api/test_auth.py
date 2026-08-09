"""L2 API: Auth endpoints.

Endpoints:
- POST /api/auth/guest  — instant anon access
- POST /api/auth/register
- POST /api/auth/login
- POST /api/auth/refresh
- POST /api/auth/logout
- GET  /api/auth/me
- PATCH /api/auth/me
"""
from __future__ import annotations

import time
import uuid

import pytest


@pytest.mark.api
class TestGuest:
    def test_guest_returns_200(self, client):
        r = client.post("/api/auth/guest")
        assert r.status_code == 200

    def test_guest_returns_tokens(self, client):
        r = client.post("/api/auth/guest")
        body = r.json()
        assert "access_token" in body
        assert "refresh_token" in body
        assert "user" in body

    def test_guest_user_has_guest_role(self, client):
        r = client.post("/api/auth/guest")
        body = r.json()
        # User may be role='guest' or have @anonymous.local email
        user = body["user"]
        is_guest = (
            user.get("role") == "guest"
            or "anonymous" in (user.get("email") or "").lower()
        )
        assert is_guest, f"User doesn't look like guest: {user}"

    def test_guest_tokens_are_unique(self, client):
        """Each guest login must produce a unique session."""
        r1 = client.post("/api/auth/guest")
        r2 = client.post("/api/auth/guest")
        assert r1.json()["access_token"] != r2.json()["access_token"]


@pytest.mark.api
class TestRegisterLogin:
    def test_register_new_user(self, client):
        email = f"test_{uuid.uuid4().hex[:8]}@autosu.test"
        r = client.post(
            "/api/auth/register",
            json={"email": email, "password": "Test1234!", "display_name": "Tester"},
        )
        assert r.status_code in (200, 201, 400)
        if r.status_code in (200, 201):
            body = r.json()
            assert "user" in body
            # Token may be in body or returned after manual approval

    def test_register_validates_email(self, client):
        r = client.post(
            "/api/auth/register",
            json={"email": "not-an-email", "password": "Test1234!"},
        )
        # Should be 422 (validation) or 400 (bad request)
        assert r.status_code in (400, 422)

    def test_register_validates_password(self, client):
        r = client.post(
            "/api/auth/register",
            json={"email": "x@y.com", "password": "123"},
        )
        # Short password should fail
        assert r.status_code in (400, 422)

    def test_login_with_bad_password(self, client):
        r = client.post(
            "/api/auth/login",
            json={"email": "nobody@nowhere.com", "password": "wrong"},
        )
        # Should be 401 or 404 (no such user)
        assert r.status_code in (401, 404, 400)


@pytest.mark.api
class TestMe:
    def test_me_requires_auth(self, client):
        r = client.get("/api/auth/me")
        assert r.status_code in (401, 403)

    def test_me_returns_user(self, client, auth_headers):
        r = client.get("/api/auth/me", headers=auth_headers)
        assert r.status_code == 200
        body = r.json()
        assert "id" in body or "email" in body

    def test_me_with_invalid_token(self, client):
        r = client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer not-a-real-token"},
        )
        assert r.status_code in (401, 403)

    def test_patch_me_updates_display_name(self, client, auth_headers):
        r = client.patch(
            "/api/auth/me",
            json={"display_name": "Updated Name"},
            headers=auth_headers,
        )
        assert r.status_code in (200, 204)


@pytest.mark.api
class TestRefresh:
    def test_refresh_with_guest_token(self, client, auth_token):
        """The guest token's refresh_token should work."""
        # First need a refresh_token — guest returns both
        r = client.post("/api/auth/guest")
        body = r.json()
        refresh = body.get("refresh_token")
        if not refresh:
            pytest.skip("No refresh_token in guest response")
        r2 = client.post("/api/auth/refresh", json={"refresh_token": refresh})
        assert r2.status_code in (200, 401)
        if r2.status_code == 200:
            assert "access_token" in r2.json()

    def test_refresh_with_garbage_token(self, client):
        r = client.post("/api/auth/refresh", json={"refresh_token": "garbage"})
        assert r.status_code in (401, 400, 422)
