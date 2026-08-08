"""User self-service and admin operations.

Self-service: ``change_password``, ``update_profile``.
Admin: ``list_users``, ``set_user_role``, ``set_user_status``, ``count_users``.

Depends on helpers from ``core.py``.
"""
from __future__ import annotations

from ...db import _utc_now, get_connection, transaction
from ...security import hash_password, verify_password
from .core import AuthError, _row_to_public, _user_by_id


# ---------------------------------------------------------------------------
# Self-service
# ---------------------------------------------------------------------------
def change_password(user_id: int, old_password: str, new_password: str) -> None:
    """Change password (after verifying old one). Also revokes all refresh tokens."""
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_not_found", 404)
    if not verify_password(old_password, str(user.get("password_hash", ""))):
        raise AuthError("invalid_old_password", 401)
    if not new_password or len(new_password) < 6:
        raise AuthError("weak_password", 400, "password must be at least 6 chars")
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
            (hash_password(new_password), now, user_id),
        )
        # Revoke all refresh tokens (force re-login on other devices)
        conn.execute("DELETE FROM refresh_tokens WHERE user_id = ?", (user_id,))


def update_profile(user_id: int, display_name: str | None = None) -> UserPublic:
    """Update profile fields. Returns updated user."""
    user = _user_by_id(user_id)
    if not user:
        raise AuthError("user_not_found", 404)
    now = _utc_now()
    if display_name is not None:
        with transaction() as conn:
            conn.execute(
                "UPDATE users SET display_name = ?, updated_at = ? WHERE id = ?",
                (display_name, now, user_id),
            )
    user = _user_by_id(user_id)
    return _row_to_public(user)


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------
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
