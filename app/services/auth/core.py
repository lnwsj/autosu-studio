"""Auth flow: register, login, refresh, logout, guest creation.

Helpers and types are kept here; admin operations live in ``user_admin.py``.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

from ...config import settings
from ...db import _utc_now, get_connection, transaction
from ...models.user import UserCreate, UserPublic
from ...security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    verify_password,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _row_to_public(row: Any) -> UserPublic:
    return UserPublic(
        id=int(row["id"]),
        email=str(row["email"]),
        display_name=str(row.get("display_name", "") or ""),
        role=str(row.get("role", "user") or "user"),
        plan=str(row.get("plan", "free") or "free"),
        status=str(row.get("status", "active") or "active"),
        created_at=str(row.get("created_at", "") or ""),
    )


def _user_by_id(user_id: int) -> dict | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def _user_by_email(email: str) -> dict | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    return dict(row) if row else None


def _issue_token_pair(user: dict) -> dict:
    """Create access + refresh tokens for a user. Persists refresh in DB."""
    access_token, access_exp = create_access_token(
        user_id=int(user["id"]),
        email=str(user["email"]),
        role=str(user.get("role", "user")),
    )
    raw_refresh, refresh_hash = generate_refresh_token()
    refresh_exp = datetime.now(timezone.utc) + timedelta(seconds=settings.auth_refresh_ttl_sec)
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO refresh_tokens (user_id, token_hash, expires_at, created_at) "
            "VALUES (?, ?, ?, ?)",
            (int(user["id"]), refresh_hash, refresh_exp.isoformat(), now),
        )
    return {
        "user": _row_to_public(user),
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "access_expires_at": access_exp,
        "refresh_expires_at": int(refresh_exp.timestamp()),
        "token_type": "bearer",
    }


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class AuthError(Exception):
    """Raised by auth_service on any auth failure."""

    def __init__(self, code: str, status_code: int = 400):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def register(payload: UserCreate) -> dict:
    """Register a new user. Returns TokenPair dict on success."""
    if _user_by_email(payload.email):
        raise AuthError("email_already_registered", 409)
    now = _utc_now()
    with transaction() as conn:
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, display_name, role, plan, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (payload.email, hash_password(payload.password), payload.display_name or "", "user", "free", "active", now),
        )
        user_id = cur.lastrowid
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_create_failed", 500)
    return _issue_token_pair(user)


def create_guest_user() -> dict:
    """Create an anonymous guest account with a random email."""
    import secrets
    nonce = secrets.token_hex(4)
    email = f"guest_{nonce}@anonymous.local"
    display = f"Guest {nonce.upper()[:4]}"
    now = _utc_now()
    with transaction() as conn:
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, display_name, role, plan, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (email, hash_password(secrets.token_urlsafe(24)), display, "guest", "free", "active", now),
        )
        user_id = cur.lastrowid
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("guest_create_failed", 500)
    return _issue_token_pair(user)


def guest_or_existing() -> dict:
    """Always return a guest session — create if needed."""
    return create_guest_user()


def login(email: str, password: str) -> dict:
    """Verify credentials and return a fresh token pair."""
    user = _user_by_email(email)
    if not user or not verify_password(password, str(user.get("password_hash", ""))):
        raise AuthError("invalid_credentials", 401)
    if str(user.get("status", "active")) != "active":
        raise AuthError("account_disabled", 403)
    return _issue_token_pair(user)


def refresh(raw_refresh: str) -> dict:
    """Rotate a refresh token: revoke old, issue new pair."""
    from ...security import hash_refresh_token as _h
    digest = _h(raw_refresh)
    conn = get_connection()
    row = conn.execute(
        "SELECT t.user_id, t.expires_at, u.* "
        "FROM refresh_tokens t JOIN users u ON u.id = t.user_id "
        "WHERE t.token_hash = ?",
        (digest,),
    ).fetchone()
    if not row:
        raise AuthError("invalid_refresh_token", 401)
    user = _user_by_id(int(row["user_id"]))
    if not user:
        raise AuthError("user_not_found", 404)
    with transaction() as conn:
        conn.execute("DELETE FROM refresh_tokens WHERE token_hash = ?", (digest,))
    return _issue_token_pair(user)


def logout(raw_refresh: str) -> None:
    """Revoke a single refresh token (idempotent)."""
    from ...security import hash_refresh_token as _h
    digest = _h(raw_refresh)
    with transaction() as conn:
        conn.execute("DELETE FROM refresh_tokens WHERE token_hash = ?", (digest,))
