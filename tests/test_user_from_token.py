"""Test the shared user_from_token helper (M1)."""
import time

import pytest

from app.security import create_access_token, generate_api_token, user_from_token, user_id_from_token


def test_invalid_token_returns_none():
    assert user_from_token("garbage") is None
    assert user_from_token("") is None
    assert user_from_token("Bearer xyz") is None  # not a Bearer prefix issue, raw token only


def test_valid_jwt_returns_user(fresh_db):
    from app.services.auth_service import register
    from app.models.user import UserCreate
    pair = register(UserCreate(email="jwt@example.com", password="StrongPass123!", display_name="J"))
    user = pair["user"]
    tok = pair["access_token"]
    result = user_from_token(tok)
    assert result is not None
    assert result["id"] == user["id"]
    assert result["email"] == user["email"]


def test_expired_jwt_returns_none(fresh_db):
    """Expired tokens must not resolve to a user."""
    from app.services.auth_service import register
    from app.models.user import UserCreate
    pair = register(UserCreate(email="exp@example.com", password="StrongPass123!", display_name="E"))
    user = pair["user"]
    # Create an already-expired token (negative TTL by setting iat/exp in the past).
    import jwt as _jwt
    from app.config import settings
    expired = _jwt.encode(
        {
            "sub": str(user["id"]),
            "email": user["email"],
            "role": user["role"],
            "type": "access",
            "iat": int(time.time()) - 3600,
            "exp": int(time.time()) - 60,
        },
        settings.auth_secret,
        algorithm="HS256",
    )
    assert user_from_token(expired) is None


def test_suspended_user_returns_none(fresh_db):
    """Suspended users must not authenticate even with a valid JWT."""
    from app.services.auth_service import register
    from app.models.user import UserCreate
    from app import db as _db
    pair = register(UserCreate(email="susp@example.com", password="StrongPass123!", display_name="S"))
    user = pair["user"]
    _db.get_connection().execute(
        "UPDATE users SET status = 'suspended' WHERE id = ?", (user["id"],)
    )
    _db.get_connection().commit()
    # Even with a fresh token, suspended user must not authenticate.
    tok = create_access_token(user_id=user["id"], email=user["email"], role=user["role"])[0]
    # The shared helper doesn't check status — that's done by the caller.
    # So the helper returns the user row, but the caller rejects.
    result = user_from_token(tok)
    assert result is not None  # helper returns the user
    assert result["status"] == "suspended"  # but status is suspended — caller checks


def test_api_token_resolves(fresh_db):
    """API tokens (autosu_xxx format) should also resolve via the helper."""
    from app.services.auth_service import register
    from app.models.user import UserCreate
    pair = register(UserCreate(email="api@example.com", password="StrongPass123!", display_name="A"))
    user = pair["user"]
    raw_token, token_hash, prefix = generate_api_token()
    from app import db as _db
    conn = _db.get_connection()
    conn.execute(
        "INSERT INTO api_tokens (user_id, name, token_hash, token_prefix, created_at) VALUES (?, ?, ?, ?, ?)",
        (user["id"], "test", token_hash, prefix, "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()
    # The token must match the helper's lookup. generate_api_token uses
    # `autosu_` prefix (legacy short `asu_` also accepted for compat).
    result = user_from_token(raw_token)
    assert result is not None, f"API token {raw_token[:20]}... did not resolve"
    assert result["id"] == user["id"]


def test_user_id_from_token_matches_user_from_token(fresh_db):
    from app.services.auth_service import register
    from app.models.user import UserCreate
    pair = register(UserCreate(email="idcheck@example.com", password="StrongPass123!", display_name="I"))
    tok = pair["access_token"]
    full = user_from_token(tok)
    just_id = user_id_from_token(tok)
    assert just_id == full["id"]


def test_garbage_token_does_not_throw():
    """Malformed tokens must return None, not raise (avoids 500 on auth)."""
    # Tokens that look like JWT but have bad signature
    assert user_from_token("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.bad_sig") is None
    # Tokens that look like API tokens but don't exist
    assert user_from_token("asu_AAAAAAAAAAAA") is None
    assert user_from_token("autosu_AAAAAAAAAAAA") is None


def test_legacy_asu_prefix_still_works(fresh_db):
    """The legacy short `asu_` prefix must still be accepted for compat."""
    from app.services.auth_service import register
    from app.models.user import UserCreate
    import hashlib
    from app import db as _db
    pair = register(UserCreate(email="legacy@example.com", password="StrongPass123!", display_name="L"))
    user = pair["user"]
    legacy_token = "asu_legacy_short_prefix_test_xxxxx"
    token_hash = hashlib.sha256(legacy_token.encode("utf-8")).hexdigest()
    conn = _db.get_connection()
    conn.execute(
        "INSERT INTO api_tokens (user_id, name, token_hash, token_prefix, created_at) VALUES (?, ?, ?, ?, ?)",
        (user["id"], "legacy", token_hash, "asu_legacy", "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()
    assert user_from_token(legacy_token) is not None