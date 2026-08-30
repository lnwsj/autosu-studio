"""
Auth service — register, login, refresh, logout, password change.
"""
from __future__ import annotations

import logging
import os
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


logger = logging.getLogger("autosu.auth_service")


# ---------------------------------------------------------------------------
# Approval workflow helpers (M12, 2026-08-30)
# ---------------------------------------------------------------------------
def _approval_required() -> bool:
    raw = os.getenv("APP_AUTH_REQUIRE_APPROVAL", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _normalize_account_status(value: Any) -> str:
    raw = str(value or "").strip().lower()
    return raw if raw in {"approved", "pending", "rejected", "disabled"} else "approved"


def _account_error_for(status: str) -> str | None:
    s = _normalize_account_status(status)
    if s == "approved":
        return None
    if s == "pending":
        return "account_pending"
    if s == "rejected":
        return "account_rejected"
    if s == "disabled":
        return "account_disabled"
    return None


def _row_to_public(row: Any) -> UserPublic:
    # sqlite3.Row supports [] access but not .get(); dict supports both.
    is_dict = isinstance(row, dict)

    def _g(key: str, default: Any = "") -> Any:
        if is_dict:
            return row.get(key, default)
        try:
            v = row[key]
        except (KeyError, IndexError):
            return default
        return v if v is not None else default

    return UserPublic(
        id=int(row["id"]),
        email=str(row["email"]),
        display_name=str(_g("display_name", "") or ""),
        role=str(_g("role", "user") or "user"),  # type: ignore[arg-type]
        plan=str(_g("plan", "free") or "free"),  # type: ignore[arg-type]
        status=str(_g("status", "active") or "active"),  # type: ignore[arg-type]
        account_status=_normalize_account_status(_g("account_status", "approved")),
        signup_source=str(_g("signup_source", "local") or "local"),
        created_at=str(_g("created_at", "") or ""),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _row_to_public(row: Any) -> UserPublic:
    # sqlite3.Row supports [] access but not .get(); dict supports both.
    is_dict = isinstance(row, dict)

    def _g(key: str, default: Any = "") -> Any:
        if is_dict:
            return row.get(key, default)
        try:
            v = row[key]
        except (KeyError, IndexError):
            return default
        return v if v is not None else default

    return UserPublic(
        id=int(row["id"]),
        email=str(row["email"]),
        display_name=str(_g("display_name", "") or ""),
        role=str(_g("role", "user") or "user"),  # type: ignore[arg-type]
        plan=str(_g("plan", "free") or "free"),  # type: ignore[arg-type]
        status=str(_g("status", "active") or "active"),  # type: ignore[arg-type]
        account_status=_normalize_account_status(_g("account_status", "approved")),
        signup_source=str(_g("signup_source", "local") or "local"),
        created_at=str(_g("created_at", "") or ""),
    )


_USER_SELECT_COLS = (
    "id, email, password_hash, display_name, role, plan, status, "
    "account_status, signup_source, approved_by, approved_at, "
    "status_updated_at, approval_note, created_at, updated_at"
)


def _user_by_id(user_id: int) -> dict | None:
    conn = get_connection()
    row = conn.execute(
        f"SELECT {_USER_SELECT_COLS} FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    return dict(row) if row else None


def _user_by_email(email: str) -> dict | None:
    conn = get_connection()
    row = conn.execute(
        f"SELECT {_USER_SELECT_COLS} FROM users WHERE email = ?",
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
    """Register a new user. Returns TokenPair dict on success.

    M12: If APP_AUTH_REQUIRE_APPROVAL=1, the new account is created with
    account_status='pending' and the response is a 202-style payload that
    signals the user to wait for admin approval.
    """
    if _user_by_email(payload.email):
        raise AuthError("email_already_registered", 409)
    pwd_hash = hash_password(payload.password)
    now = _utc_now()
    account_status = "pending" if _approval_required() else "approved"
    signup_source = "local"
    with transaction() as conn:
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, display_name, role, plan, status, "
            "account_status, signup_source, approved_by, approved_at, status_updated_at, "
            "approval_note, created_at, updated_at) "
            "VALUES (?, ?, ?, 'user', 'free', 'active', ?, ?, 0, ?, ?, '', ?, ?)",
            (
                payload.email.lower(),
                pwd_hash,
                payload.display_name,
                account_status,
                signup_source,
                now if account_status == "approved" else "",
                now,
                now,
                now,
            ),
        )
        user_id = int(cur.lastrowid)
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_creation_failed", 500)
    if account_status == "pending":
        # Don't issue tokens — user must wait for admin approval.
        return {
            "pending_approval": True,
            "message": "account_pending_approval",
            "user": _row_to_public(user).model_dump(),
            "account_status": account_status,
        }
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
    """Verify credentials. Returns TokenPair dict on success.

    M12: also enforce account_status:
      - pending   → 403 account_pending
      - rejected  → 403 account_rejected
      - disabled  → 403 account_disabled
      - approved  → proceed
    """
    user = _user_by_email(email)
    if not user:
        raise AuthError("invalid_credentials", 401)
    if str(user.get("status", "active")).lower() == "suspended":
        raise AuthError("account_suspended", 403)
    account_error = _account_error_for(user.get("account_status", "approved"))
    if account_error:
        raise AuthError(account_error, 403)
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
    now = _utc_now()
    with transaction() as conn:
        conn.execute("DELETE FROM refresh_tokens WHERE token_hash = ?", (old_digest,))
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


def list_users(limit: int = 100, offset: int = 0, account_status: str | None = None) -> list[UserPublic]:
    conn = get_connection()
    sql = (
        f"SELECT {_USER_SELECT_COLS} FROM users"
    )
    params: tuple = ()
    if account_status:
        sql += " WHERE account_status = ?"
        params = (account_status,)
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params = params + (limit, offset)
    rows = conn.execute(sql, params).fetchall()
    return [_row_to_public(r) for r in rows]


def count_users(account_status: str | None = None) -> int:
    conn = get_connection()
    if account_status:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE account_status = ?",
            (account_status,),
        ).fetchone()
    else:
        row = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()
    return int(row["c"]) if row else 0


def set_account_status(
    user_id: int,
    new_status: str,
    *,
    actor_id: int,
    note: str = "",
) -> UserPublic:
    """Admin: approve / reject / disable a user account.

    Actions:
      - approve  → status='approved', approved_by=actor, approved_at=now
      - reject   → status='rejected', approval_note=note
      - disable  → status='disabled'  (was approved, now blocked)
      - pending  → status='pending', approved_by=0, approved_at=''
    """
    if new_status not in {"approved", "pending", "rejected", "disabled"}:
        raise AuthError("invalid_account_status", 400)
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_not_found", 404)
    now = _utc_now()
    if new_status == "approved":
        approved_by = int(actor_id)
        approved_at = now
    else:
        # Clear approval markers when demoting out of approved.
        approved_by = 0
        approved_at = ""
    with transaction() as conn:
        conn.execute(
            "UPDATE users SET account_status = ?, approved_by = ?, approved_at = ?, "
            "status_updated_at = ?, approval_note = ?, updated_at = ? "
            "WHERE id = ?",
            (
                new_status,
                approved_by,
                approved_at,
                now,
                note,
                now,
                user_id,
            ),
        )
        if new_status in {"rejected", "disabled"}:
            # Invalidate all refresh tokens to lock them out.
            conn.execute("DELETE FROM refresh_tokens WHERE user_id = ?", (user_id,))
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_not_found", 404)
    logger.info(
        "account_status change: user=%d actor=%d new=%s",
        user_id, actor_id, new_status,
    )
    return _row_to_public(user)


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
    "set_account_status",
    "count_users",
]
