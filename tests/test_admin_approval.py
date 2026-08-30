"""Tests for membership approval workflow (M12, 2026-08-30)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ---------------------------------------------------------------------------
# 1. Unit tests (no DB)
# ---------------------------------------------------------------------------
def test_normalize_account_status_basic():
    from app.services.auth_service import _normalize_account_status
    assert _normalize_account_status("approved") == "approved"
    assert _normalize_account_status("PENDING") == "pending"
    assert _normalize_account_status("rejected") == "rejected"
    assert _normalize_account_status("disabled") == "disabled"
    # Unknown → approved
    assert _normalize_account_status("garbage") == "approved"
    assert _normalize_account_status(None) == "approved"
    assert _normalize_account_status("") == "approved"
    print("[OK] normalize_account_status_basic")


def test_account_error_for_each_state():
    from app.services.auth_service import _account_error_for
    assert _account_error_for("approved") is None
    assert _account_error_for("pending") == "account_pending"
    assert _account_error_for("rejected") == "account_rejected"
    assert _account_error_for("disabled") == "account_disabled"
    # Unknown → also "no error" (treated as approved by normalize)
    assert _account_error_for("garbage") is None
    print("[OK] account_error_for_each_state")


def test_approval_required_default_off():
    """APP_AUTH_REQUIRE_APPROVAL defaults to 0 (off) so dev mode still works."""
    from app.services.auth_service import _approval_required
    os.environ.pop("APP_AUTH_REQUIRE_APPROVAL", None)
    assert _approval_required() is False
    os.environ["APP_AUTH_REQUIRE_APPROVAL"] = "1"
    assert _approval_required() is True
    os.environ["APP_AUTH_REQUIRE_APPROVAL"] = "true"
    assert _approval_required() is True
    os.environ["APP_AUTH_REQUIRE_APPROVAL"] = "0"
    assert _approval_required() is False
    print("[OK] approval_required_default_off")


# ---------------------------------------------------------------------------
# 2. User model
# ---------------------------------------------------------------------------
def test_userpublic_account_status_default():
    from app.models.user import UserPublic
    u = UserPublic(id=1, email="a@b.com", display_name="A")
    assert u.account_status == "approved"
    assert u.role == "user"
    assert u.plan == "free"
    print("[OK] userpublic_account_status_default")


def test_userpublic_role_acceptance():
    from app.models.user import UserPublic
    for role in ("user", "admin", "guest", "owner", "superadmin"):
        u = UserPublic(id=1, email="a@b.com", role=role)
        assert u.role == role
    print("[OK] userpublic_role_acceptance")


def test_userout_includes_approval_fields():
    from app.models.user import UserOut
    u = UserOut(
        id=1,
        email="a@b.com",
        display_name="A",
        approved_by=42,
        approved_at="2026-08-30T00:00:00Z",
        approval_note="Looks good",
    )
    assert u.approved_by == 42
    assert u.approved_at == "2026-08-30T00:00:00Z"
    assert u.approval_note == "Looks good"
    print("[OK] userout_includes_approval_fields")


# ---------------------------------------------------------------------------
# 3. DB tests (run via pytest)
# ---------------------------------------------------------------------------
def _create_user_row(user_id: int, email: str, *, role: str = "user",
                    account_status: str = "approved") -> None:
    """Helper to insert a user row so FK constraints don't fail."""
    from app.db import transaction, _utc_now
    from app.security import hash_password
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO users (id, email, password_hash, display_name, role, plan, status, "
            "account_status, signup_source, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, email.lower(), hash_password("x"), f"User {user_id}",
             role, "free", "active", account_status, "local", now, now),
        )


def test_register_pending_when_approval_required(temp_db, monkeypatch):
    """When APP_AUTH_REQUIRE_APPROVAL=1, register() should NOT issue tokens."""
    monkeypatch.setenv("APP_AUTH_REQUIRE_APPROVAL", "1")
    # Re-init schema with env in place (the fixture has already run init_schema).
    from app.models.user import UserCreate
    from app.services.auth_service import register
    payload = UserCreate(email="newuser@example.com", password="hunter22", display_name="New")
    result = register(payload)
    assert result.get("pending_approval") is True
    assert result.get("account_status") == "pending"
    assert "user" in result
    assert "access_token" not in result  # no token issued
    print("[OK] register_pending_when_approval_required")


def test_login_blocked_for_pending(temp_db):
    """Login should return AuthError('account_pending', 403) for pending users."""
    _create_user_row(100, "pending@example.com", account_status="pending")
    from app.services.auth_service import login, AuthError
    try:
        login("pending@example.com", "x")
        assert False, "expected AuthError"
    except AuthError as exc:
        assert exc.code == "account_pending"
        assert exc.status_code == 403
    print("[OK] login_blocked_for_pending")


def test_login_blocked_for_rejected(temp_db):
    _create_user_row(101, "rejected@example.com", account_status="rejected")
    from app.services.auth_service import login, AuthError
    try:
        login("rejected@example.com", "x")
        assert False, "expected AuthError"
    except AuthError as exc:
        assert exc.code == "account_rejected"
    print("[OK] login_blocked_for_rejected")


def test_login_blocked_for_disabled(temp_db):
    _create_user_row(102, "disabled@example.com", account_status="disabled")
    from app.services.auth_service import login, AuthError
    try:
        login("disabled@example.com", "x")
        assert False, "expected AuthError"
    except AuthError as exc:
        assert exc.code == "account_disabled"
    print("[OK] login_blocked_for_disabled")


def test_login_allowed_for_approved(temp_db):
    _create_user_row(103, "approved@example.com", account_status="approved")
    from app.services.auth_service import login
    out = login("approved@example.com", "x")
    assert "access_token" in out
    assert out["user"]["account_status"] == "approved"
    print("[OK] login_allowed_for_approved")


def test_set_account_status_approve(temp_db):
    _create_user_row(200, "approve@example.com", account_status="pending")
    from app.services.auth_service import set_account_status, _user_by_id
    out = set_account_status(200, "approved", actor_id=999, note="vetted")
    assert out.account_status == "approved"
    user = _user_by_id(200)
    assert user["approved_by"] == 999
    assert user["approval_note"] == "vetted"
    assert user["approved_at"] != ""
    print("[OK] set_account_status_approve")


def test_set_account_status_reject(temp_db):
    _create_user_row(201, "reject@example.com", account_status="pending")
    from app.services.auth_service import set_account_status, _user_by_id
    out = set_account_status(201, "rejected", actor_id=999, note="spam")
    assert out.account_status == "rejected"
    # approval_note is on UserOut only — check via raw row
    user = _user_by_id(201)
    assert user["approval_note"] == "spam"
    print("[OK] set_account_status_reject")


def test_set_account_status_disable_invalidates_refresh_tokens(temp_db):
    _create_user_row(202, "disable@example.com", account_status="approved")
    from app.db import transaction, _utc_now, get_connection
    import hashlib
    token_hash = hashlib.sha256(b"some-token").hexdigest()
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO refresh_tokens (user_id, token_hash, expires_at, created_at) "
            "VALUES (?, ?, ?, ?)",
            (202, token_hash, "2099-01-01T00:00:00", now),
        )
    from app.services.auth_service import set_account_status
    set_account_status(202, "disabled", actor_id=999, note="abuse")
    conn = get_connection()
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM refresh_tokens WHERE user_id = ?", (202,)
    ).fetchone()
    assert int(row["c"]) == 0
    print("[OK] set_account_status_disable_invalidates_refresh_tokens")


def test_set_account_status_invalid_status(temp_db):
    _create_user_row(203, "bad@example.com")
    from app.services.auth_service import set_account_status, AuthError
    try:
        set_account_status(203, "BOGUS", actor_id=999)
        assert False, "expected AuthError"
    except AuthError as exc:
        assert exc.code == "invalid_account_status"
    print("[OK] set_account_status_invalid_status")


def test_list_users_with_account_status_filter(temp_db):
    _create_user_row(300, "approved1@x.com", account_status="approved")
    _create_user_row(301, "pending1@x.com", account_status="pending")
    _create_user_row(302, "pending2@x.com", account_status="pending")
    _create_user_row(303, "approved2@x.com", account_status="approved")
    from app.services.auth_service import list_users, count_users
    assert count_users() == 4
    assert count_users(account_status="pending") == 2
    assert count_users(account_status="approved") == 2

    pending = list_users(account_status="pending")
    assert len(pending) == 2
    assert all(u.account_status == "pending" for u in pending)
    print("[OK] list_users_with_account_status_filter")


if __name__ == "__main__":
    test_normalize_account_status_basic()
    test_account_error_for_each_state()
    test_approval_required_default_off()
    test_userpublic_account_status_default()
    test_userpublic_role_acceptance()
    test_userout_includes_approval_fields()
    print("\n*** 6/6 unit tests passed ***")
    print("Run `pytest tests/test_admin_approval.py -v` for DB-dependent tests.")
