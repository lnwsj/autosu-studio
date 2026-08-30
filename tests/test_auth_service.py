"""Test auth_service: register, login, refresh, password hashing, change_password.

NOTE: All imports are LAZY (inside test functions) so the test module
itself doesn't capture stale module references before conftest's
sys.modules reset.
"""
import os

import pytest

# Top-level imports are SAFE (no app.*) — only stdlib + pytest.
from app.security import hash_password, verify_password  # this one is safe — security.py has no env deps


def _register(email: str, password: str = "StrongPass123!", display_name: str = "Tester"):
    """Late import so the module is re-loaded fresh per test."""
    from app.models.user import UserCreate
    from app.services.auth_service import register
    return register(UserCreate(email=email, password=password, display_name=display_name))


def test_register_creates_user(fresh_db):
    out = _register(email="alice@example.com", display_name="Alice")
    assert out["user"]["email"] == "alice@example.com"
    assert out["user"]["display_name"] == "Alice"
    assert out["user"]["id"] > 0
    assert out["access_token"]


def test_register_duplicate_email_raises(fresh_db):
    from app.services.auth_service import AuthError
    _register(email="dup@example.com")
    with pytest.raises(AuthError) as exc:
        _register(email="dup@example.com")
    assert exc.value.code == "email_already_registered"


def test_register_short_password_rejected_by_pydantic(fresh_db):
    """Pydantic UserCreate enforces min_length=8 at the schema boundary.

    The service-layer 'weak_password' check is unreachable from the public
    API since Pydantic validates first. We assert the boundary behaviour.
    """
    from pydantic import ValidationError
    from app.models.user import UserCreate
    with pytest.raises(ValidationError) as exc:
        UserCreate(email="weak@example.com", password="short", display_name="x")
    assert "at least 8 characters" in str(exc.value)


def test_register_normalizes_email_case(fresh_db):
    out = _register(email="Bob@Example.COM")
    assert out["user"]["email"] == "bob@example.com"


def test_login_with_correct_password(fresh_db):
    from app.services.auth_service import login
    _register(email="login@example.com")
    pair = login(email="login@example.com", password="StrongPass123!")
    assert pair["access_token"]
    assert pair["refresh_token"]


def test_login_with_wrong_password_raises(fresh_db):
    from app.services.auth_service import AuthError, login
    _register(email="wrong@example.com")
    with pytest.raises(AuthError) as exc:
        login(email="wrong@example.com", password="BadPass123!")
    assert exc.value.code == "invalid_credentials"


def test_login_unknown_email_raises(fresh_db):
    from app.services.auth_service import AuthError, login
    with pytest.raises(AuthError) as exc:
        login(email="nobody@example.com", password="StrongPass123!")
    assert exc.value.code == "invalid_credentials"


def test_refresh_token_works_once_then_revoked(fresh_db):
    from app.services.auth_service import login, refresh
    _register(email="rt@example.com")
    pair = login(email="rt@example.com", password="StrongPass123!")
    new_access = refresh(pair["refresh_token"])
    assert new_access["access_token"]
    with pytest.raises(Exception):
        refresh(pair["refresh_token"])


def test_change_password_requires_correct_old(fresh_db):
    from app.services.auth_service import change_password, login
    _register(email="pw@example.com", password="OldPass123!")
    user = login(email="pw@example.com", password="OldPass123!")["user"]
    # Wrong old password rejected
    with pytest.raises(Exception):
        change_password(user_id=user["id"], old_password="WRONG", new_password="NewPass456!")
    # Correct old password accepted
    change_password(user_id=user["id"], old_password="OldPass123!", new_password="NewPass456!")
    # Login with new password works (proves the password was actually updated)
    pair = login(email="pw@example.com", password="NewPass456!")
    assert pair["access_token"]


def test_password_hash_roundtrip():
    h = hash_password("hello world")
    assert verify_password("hello world", h)
    assert not verify_password("hello worlD", h)


def test_password_hash_truncates_at_72_bytes():
    long = "a" * 100
    short = "a" * 72
    h = hash_password(long)
    assert verify_password(short, h) is True
    weird = "a" * 72 + "DIFFERENT"
    assert verify_password(weird, h) is True


def test_guest_or_existing_returns_user(fresh_db):
    from app.services.auth_service import guest_or_existing
    u = guest_or_existing()
    assert u["user"]["role"] == "guest"
    assert u["user"]["id"] > 0