"""
Auth service — register, login, refresh, logout, password change.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import settings
from ..db import _utc_now, get_connection, transaction
from ..models.user import UserCreate, UserPublic
from ..security import (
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
        role=str(row.get("role", "user") or "user"),  # type: ignore[arg-type]
        plan=str(row.get("plan", "free") or "free"),  # type: ignore[arg-type]
        status=str(row.get("status", "active") or "active"),  # type: ignore[arg-type]
        created_at=str(row.get("created_at", "") or ""),
    )


def _user_by_id(user_id: int) -> dict | None:
    conn = get_connection()
    row = conn.execute(
        "SELECT id, email, password_hash, display_name, role, plan, status, created_at, updated_at "
        "FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    return dict(row) if row else None


def _user_by_email(email: str) -> dict | None:
    conn = get_connection()
    row = conn.execute(
        "SELECT id, email, password_hash, display_name, role, plan, status, created_at, updated_at "
        "FROM users WHERE email = ?",
        (email.lower(),),
    ).fetchone()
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
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "access_expires_at": access_exp,
        "refresh_expires_at": int(refresh_exp.timestamp()),
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
class AuthError(Exception):
    """Raised by auth_service on any auth failure."""

    def __init__(self, code: str, status_code: int = 400):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


def register(payload: UserCreate) -> dict:
    """Register a new user. Returns TokenPair dict on success."""
    if _user_by_email(payload.email):
        raise AuthError("email_already_registered", 409)
    pwd_hash = hash_password(payload.password)
    now = _utc_now()
    with transaction() as conn:
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, display_name, role, plan, status, created_at, updated_at) "
            "VALUES (?, ?, ?, 'user', 'free', 'active', ?, ?)",
            (payload.email.lower(), pwd_hash, payload.display_name, now, now),
        )
        user_id = int(cur.lastrowid)
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_creation_failed", 500)
    tokens = _issue_token_pair(user)
    return {
        "user": _row_to_public(user).model_dump(),
        **tokens,
    }


def create_guest_user() -> dict:
    """Create an anonymous guest user. Returns TokenPair dict.

    Guest user:
      - email: guest_<short_uuid>@anonymous.local
      - password: random 32-byte secret (kept in DB, no plaintext)
      - display_name: "Guest <short_id>"
      - role: 'guest' (admin can identify in DB)
      - plan: 'free' (no limits beyond normal free)
    """
    import secrets as _secrets
    short_id = _secrets.token_hex(4)  # 8 hex chars
    email = f"guest_{short_id}@anonymous.local"
    display_name = f"Guest {short_id[:4].upper()}"
    random_pw = _secrets.token_urlsafe(32)
    pwd_hash = hash_password(random_pw)
    now = _utc_now()
    with transaction() as conn:
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, display_name, role, plan, status, created_at, updated_at) "
            "VALUES (?, ?, ?, 'guest', 'free', 'active', ?, ?)",
            (email.lower(), pwd_hash, display_name, now, now),
        )
        user_id = int(cur.lastrowid)
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("guest_creation_failed", 500)
    tokens = _issue_token_pair(user)
    return {
        "user": _row_to_public(user).model_dump(),
        **tokens,
    }


def guest_or_existing() -> dict:
    """Idempotent guest: if `DEFAULT_GUEST_EMAIL` exists, log in as them;
    else create. This makes /api/auth/guest stable across the session.
    """
    from ..config import settings as _settings
    email = (getattr(_settings, "default_guest_email", "") or "").lower()
    if not email:
        return create_guest_user()
    existing = _user_by_email(email)
    if existing:
        # Re-issue tokens (no password check; guest email is server-controlled)
        tokens = _issue_token_pair(existing)
        return {
            "user": _row_to_public(existing).model_dump(),
            **tokens,
        }
    return create_guest_user()


def login(email: str, password: str) -> dict:
    """Verify credentials. Returns TokenPair dict on success."""
    user = _user_by_email(email)
    if not user:
        raise AuthError("invalid_credentials", 401)
    if str(user.get("status", "active")).lower() == "suspended":
        raise AuthError("account_suspended", 403)
    if not verify_password(password, str(user.get("password_hash", ""))):
        raise AuthError("invalid_credentials", 401)
    tokens = _issue_token_pair(user)
    return {
        "user": _row_to_public(user).model_dump(),
        **tokens,
    }


def refresh(raw_refresh: str) -> dict:
    """Rotate a refresh token. Returns new access + new refresh (old revoked)."""
    from ..deps import verify_refresh_token

    row = verify_refresh_token(raw_refresh)
    if not row:
        raise AuthError("invalid_refresh_token", 401)
    user = _user_by_id(int(row["user_id"]))
    if not user:
        raise AuthError("user_not_found", 401)
    # Rotate: revoke old, issue new
    from ..security import hash_refresh_token as _h

    old_digest = _h(raw_refresh)
    with transaction() as conn:
        deleted = conn.execute("DELETE FROM refresh_tokens WHERE token_hash = ?", (old_digest,))
        if deleted.rowcount != 1:
            raise AuthError("invalid_refresh_token", 401)
    tokens = _issue_token_pair(user)
    return tokens


def logout(raw_refresh: str) -> None:
    """Revoke a single refresh token (idempotent)."""
    from ..security import hash_refresh_token as _h

    digest = _h(raw_refresh)
    with transaction() as conn:
        conn.execute("DELETE FROM refresh_tokens WHERE token_hash = ?", (digest,))


def change_password(user_id: int, old_password: str, new_password: str) -> None:
    """Change password (after verifying old one). Also revokes all refresh tokens."""
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_not_found", 404)
    if not verify_password(old_password, str(user.get("password_hash", ""))):
        raise AuthError("invalid_credentials", 401)
    new_hash = hash_password(new_password)
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
            (new_hash, now, user_id),
        )
        conn.execute("DELETE FROM refresh_tokens WHERE user_id = ?", (user_id,))


def update_profile(user_id: int, display_name: str | None = None) -> UserPublic:
    """Update user profile fields (currently display_name)."""
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_not_found", 404)
    updates: list[str] = []
    args: list[Any] = []
    if display_name is not None:
        updates.append("display_name = ?")
        args.append(display_name)
    if not updates:
        return _row_to_public(user)
    updates.append("updated_at = ?")
    args.append(_utc_now())
    args.append(user_id)
    with transaction() as conn:
        conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", tuple(args))
    user = _user_by_id(user_id)
    return _row_to_public(user)


def list_users(limit: int = 100, offset: int = 0) -> list[UserPublic]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, email, display_name, role, plan, status, created_at "
        "FROM users ORDER BY id DESC LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()
    return [_row_to_public(r) for r in rows]


def set_user_role(user_id: int, role: str) -> UserPublic:
    if role not in {"user", "admin"}:
        raise AuthError("invalid_role", 400)
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "UPDATE users SET role = ?, updated_at = ? WHERE id = ?",
            (role, now, user_id),
        )
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_not_found", 404)
    return _row_to_public(user)


def set_user_status(user_id: int, status_val: str) -> UserPublic:
    if status_val not in {"active", "suspended"}:
        raise AuthError("invalid_status", 400)
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "UPDATE users SET status = ?, updated_at = ? WHERE id = ?",
            (status_val, now, user_id),
        )
        if status_val == "suspended":
            conn.execute("DELETE FROM refresh_tokens WHERE user_id = ?", (user_id,))
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_not_found", 404)
    return _row_to_public(user)


def count_users() -> int:
    conn = get_connection()
    row = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()
    return int(row["c"]) if row else 0


__all__ = [
    "AuthError",
    "register",
    "login",
    "refresh",
    "logout",
    "change_password",
    "update_profile",
    "list_users",
    "set_user_role",
    "set_user_status",
    "count_users",
]
