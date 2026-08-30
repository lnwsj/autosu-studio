"""Test that critical DB indexes exist (M11)."""
import pytest


def test_jobs_indexes_exist(fresh_db):
    """The schema must include indexes for finished_at + expired_at (M11)."""
    from app import db as _db
    conn = _db.get_connection()
    cur = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='jobs'"
    )
    indexes = {row["name"] for row in cur.fetchall()}
    # Required by retention sweep + gallery queries.
    for required in ("idx_jobs_finished", "idx_jobs_expired"):
        assert required in indexes, f"missing index: {required}; have: {indexes}"


def test_users_email_is_unique(fresh_db):
    """email UNIQUE constraint is critical (prevents duplicate registration)."""
    from app.services.auth_service import register, AuthError
    from app.models.user import UserCreate
    register(UserCreate(email="dup@example.com", password="StrongPass123!", display_name="D"))
    with pytest.raises(AuthError):
        register(UserCreate(email="dup@example.com", password="StrongPass456!", display_name="D"))


def test_api_tokens_token_hash_unique(fresh_db):
    """api_tokens.token_hash UNIQUE constraint — must be enforced at DB level."""
    from app import db as _db
    from app.security import generate_api_token
    from app.services.auth_service import register
    from app.models.user import UserCreate
    import sqlite3
    pair = register(UserCreate(email="unique@example.com", password="StrongPass123!", display_name="U"))
    user_id = pair["user"]["id"]
    raw, token_hash, prefix = generate_api_token()
    conn = _db.get_connection()
    conn.execute(
        "INSERT INTO api_tokens (user_id, name, token_hash, token_prefix, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, "first", token_hash, prefix, "2026-01-01"),
    )
    conn.commit()
    # Second insert with same hash must fail.
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO api_tokens (user_id, name, token_hash, token_prefix, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, "second", token_hash, prefix, "2026-01-01"),
        )
    conn.rollback()