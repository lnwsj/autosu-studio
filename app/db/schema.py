"""
AutoSu Studio — Database schema + migrations.

Contains:
- ``SCHEMA_SQL_SQLITE`` / ``SCHEMA_SQL_MYSQL`` — DDL for all tables
- ``_MIGRATIONS_SQLITE`` / ``_MIGRATIONS_MYSQL`` — column-level migrations
- ``_apply_migrations`` — idempotent ALTER TABLE for new columns
- ``init_schema`` — create all tables + run migrations (call on startup)
- ``_utc_now`` — UTC ISO-8601 timestamp helper (used everywhere)

Same SQL schema, same public API. See ``__init__.py`` for re-exports.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from .connection import DB_BACKEND, get_connection


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Schema (works for both backends — placeholders are translated, DDL adjusted)
# ---------------------------------------------------------------------------
SCHEMA_SQL_SQLITE = """
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    email           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash   TEXT NOT NULL,
    display_name    TEXT NOT NULL DEFAULT '',
    role            TEXT NOT NULL DEFAULT 'user',
    plan            TEXT NOT NULL DEFAULT 'free',
    status          TEXT NOT NULL DEFAULT 'active',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    token_hash      TEXT NOT NULL UNIQUE,
    expires_at      TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    last_used_at    TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_refresh_user ON refresh_tokens(user_id);

CREATE TABLE IF NOT EXISTS jobs (
    id              TEXT PRIMARY KEY,
    user_id         INTEGER NOT NULL,
    mode            TEXT NOT NULL DEFAULT 'autosu_only',
    status          TEXT NOT NULL DEFAULT 'pending',
    input_path      TEXT NOT NULL DEFAULT '',
    input_filename  TEXT NOT NULL DEFAULT '',
    input_size      INTEGER NOT NULL DEFAULT 0,
    settings_json   TEXT NOT NULL DEFAULT '{}',
    progress_pct    INTEGER NOT NULL DEFAULT 0,
    progress_msg    TEXT NOT NULL DEFAULT '',
    error           TEXT NOT NULL DEFAULT '',
    output_paths    TEXT NOT NULL DEFAULT '[]',
    output_zip_path TEXT NOT NULL DEFAULT '',
    total_outputs   INTEGER NOT NULL DEFAULT 0,
    total_output_bytes INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL DEFAULT '',
    started_at      TEXT NOT NULL DEFAULT '',
    finished_at     TEXT NOT NULL DEFAULT '',
    expired_at      TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_jobs_user_status ON jobs(user_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at);

CREATE TABLE IF NOT EXISTS job_events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          TEXT NOT NULL,
    ts              TEXT NOT NULL,
    level           TEXT NOT NULL DEFAULT 'info',
    message         TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_events_job ON job_events(job_id, id);

CREATE TABLE IF NOT EXISTS api_tokens (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    name            TEXT NOT NULL,
    token_hash      TEXT NOT NULL UNIQUE,
    token_prefix    TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    last_used_at    TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_api_tokens_user ON api_tokens(user_id);

CREATE TABLE IF NOT EXISTS batches (
    id              TEXT PRIMARY KEY,
    user_id         INTEGER NOT NULL,
    name            TEXT NOT NULL DEFAULT '',
    settings_json   TEXT NOT NULL DEFAULT '{}',
    total_jobs      INTEGER NOT NULL DEFAULT 0,
    completed_jobs  INTEGER NOT NULL DEFAULT 0,
    error_jobs      INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'pending',
    created_at      TEXT NOT NULL,
    finished_at     TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_batches_user ON batches(user_id, created_at);

;
"""


SCHEMA_SQL_MYSQL = """
CREATE TABLE IF NOT EXISTS users (
    id              INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    email           VARCHAR(255) NOT NULL,
    password_hash   TEXT NOT NULL,
    display_name    VARCHAR(255) NOT NULL DEFAULT '',
    role            VARCHAR(32) NOT NULL DEFAULT 'user',
    plan            VARCHAR(32) NOT NULL DEFAULT 'free',
    status          VARCHAR(32) NOT NULL DEFAULT 'active',
    created_at      VARCHAR(64) NOT NULL,
    updated_at      VARCHAR(64) NOT NULL DEFAULT '',
    UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id              INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    token_hash      VARCHAR(128) NOT NULL,
    expires_at      VARCHAR(64) NOT NULL,
    created_at      VARCHAR(64) NOT NULL,
    last_used_at    VARCHAR(64) NOT NULL DEFAULT '',
    UNIQUE KEY uq_refresh_token (token_hash),
    KEY idx_refresh_user (user_id),
    CONSTRAINT fk_refresh_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS jobs (
    id              VARCHAR(64) NOT NULL PRIMARY KEY,
    user_id         INT NOT NULL,
    mode            VARCHAR(64) NOT NULL DEFAULT 'autosu_only',
    status          VARCHAR(32) NOT NULL DEFAULT 'pending',
    input_path      TEXT NOT NULL,
    input_filename  VARCHAR(255) NOT NULL DEFAULT '',
    input_size      BIGINT NOT NULL DEFAULT 0,
    settings_json   TEXT NOT NULL,
    progress_pct    INT NOT NULL DEFAULT 0,
    progress_msg    TEXT NOT NULL,
    error           TEXT NOT NULL,
    output_paths    TEXT NOT NULL,
    output_zip_path TEXT NOT NULL,
    total_outputs   INT NOT NULL DEFAULT 0,
    total_output_bytes BIGINT NOT NULL DEFAULT 0,
    created_at      VARCHAR(64) NOT NULL,
    updated_at      VARCHAR(64) NOT NULL DEFAULT '',
    started_at      VARCHAR(64) NOT NULL DEFAULT '',
    finished_at     VARCHAR(64) NOT NULL DEFAULT '',
    expired_at      VARCHAR(64) NOT NULL DEFAULT '',
    KEY idx_jobs_user_status (user_id, status, created_at),
    KEY idx_jobs_status_created (status, created_at),
    CONSTRAINT fk_jobs_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS job_events (
    id              INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    job_id          VARCHAR(64) NOT NULL,
    ts              VARCHAR(64) NOT NULL,
    level           VARCHAR(32) NOT NULL DEFAULT 'info',
    message         TEXT NOT NULL,
    KEY idx_events_job (job_id, id),
    CONSTRAINT fk_events_job FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS api_tokens (
    id              INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    name            VARCHAR(255) NOT NULL,
    token_hash      VARCHAR(128) NOT NULL,
    token_prefix    VARCHAR(32) NOT NULL,
    created_at      VARCHAR(64) NOT NULL,
    last_used_at    VARCHAR(64) NOT NULL DEFAULT '',
    UNIQUE KEY uq_api_token_hash (token_hash),
    KEY idx_api_tokens_user (user_id),
    CONSTRAINT fk_api_tokens_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS batches (
    id              VARCHAR(64) NOT NULL PRIMARY KEY,
    user_id         INT NOT NULL,
    name            VARCHAR(255) NOT NULL DEFAULT '',
    settings_json   TEXT NOT NULL,
    total_jobs      INT NOT NULL DEFAULT 0,
    completed_jobs  INT NOT NULL DEFAULT 0,
    error_jobs      INT NOT NULL DEFAULT 0,
    status          VARCHAR(32) NOT NULL DEFAULT 'pending',
    created_at      VARCHAR(64) NOT NULL,
    finished_at     VARCHAR(64) NOT NULL DEFAULT '',
    KEY idx_batches_user (user_id, created_at),
    CONSTRAINT fk_batches_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""


# Idempotent column migrations — table, column, type (backend-specific syntax)
_MIGRATIONS_SQLITE: tuple[tuple[str, str, str], ...] = (
    ("jobs", "batch_id", "TEXT NOT NULL DEFAULT ''"),
    ("jobs", "client_ip", "TEXT NOT NULL DEFAULT ''"),
)
_MIGRATIONS_MYSQL: tuple[tuple[str, str, str], ...] = (
    ("jobs", "batch_id", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("jobs", "client_ip", "VARCHAR(64) NOT NULL DEFAULT ''"),
)


def _apply_migrations(conn) -> None:
    """Run column-level migrations. Idempotent (skip if column already exists)."""
    migrations = _MIGRATIONS_SQLITE if DB_BACKEND == "sqlite" else _MIGRATIONS_MYSQL
    for table, col, dtype in migrations:
        try:
            if DB_BACKEND == "sqlite":
                rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
                existing = {str(r[1]) for r in rows}
            else:
                cur = conn.cursor()
                cur.execute(
                    "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
                    (os.getenv("DB_NAME", "autosu"), table),
                )
                existing = {row["COLUMN_NAME"] for row in cur.fetchall()}
        except Exception:
            existing = set()
        if col not in existing:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {dtype}")
                conn.commit()
            except Exception:
                pass


def init_schema() -> None:
    """Create all tables + indexes. Idempotent — safe to call on every startup."""
    from .connection import _split_statements
    conn = get_connection()
    schema = SCHEMA_SQL_SQLITE if DB_BACKEND == "sqlite" else SCHEMA_SQL_MYSQL
    if hasattr(conn, "executescript"):
        conn.executescript(schema)
    else:
        for stmt in _split_statements(schema):
            if stmt.strip():
                conn.execute(stmt)
    _apply_migrations(conn)
