"""
AutoSu Studio — Database adapter.

Supports two backends:
- ``sqlite`` (default for local dev) — single-file, zero-config
- ``mysql`` (production multi-user) — connection pool, true concurrency

Selection via ``DB_BACKEND`` env var. Same SQL schema, same public API:
``get_connection()``, ``transaction()``, ``init_schema()``, ``jload()``,
``jdump()``, ``row_to_dict()``.

MySQL setup (one-time):
    CREATE DATABASE autosu CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
    CREATE USER 'autosu'@'<autosu-host>' IDENTIFIED BY '<password>';
    GRANT ALL PRIVILEGES ON autosu.* TO 'autosu'@'<autosu-host>';
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DB_PATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Backend selection
# ---------------------------------------------------------------------------
DB_BACKEND: str = os.getenv("DB_BACKEND", "sqlite").strip().lower()
if DB_BACKEND not in ("sqlite", "mysql"):
    DB_BACKEND = "sqlite"


# ---------------------------------------------------------------------------
# MySQL: pooled connection (dbutils.PooledDB + pymysql)
# ---------------------------------------------------------------------------
class _MySQLConnection:
    """Thin pymysql wrapper exposing a sqlite3-like interface.

    Lets the rest of the codebase call ``conn.execute(sql, params)``,
    ``conn.fetchone()``, ``conn.fetchall()``, ``conn.commit()`` etc.
    without caring about the backend.
    """

    __slots__ = ("_raw", "_dict", "_row_class")

    def __init__(self, raw_conn, dict_cursor: bool = True) -> None:
        self._raw = raw_conn
        self._dict = dict_cursor
        # pymysql.cursors.DictCursor makes .fetch*() return dicts already
        self._row_class = None  # sqlite-compat: not needed; row_to_dict handles dicts

    # ---- cursor + execute ----
    def cursor(self):
        import pymysql.cursors
        if self._dict:
            return self._raw.cursor(pymysql.cursors.DictCursor)
        return self._raw.cursor()

    def execute(self, sql: str, params: tuple | dict | list | None = None):
        translated = _mysql_translate(sql)
        cur = self.cursor()
        if params is None:
            cur.execute(translated)
        else:
            cur.execute(translated, params)
        return cur

    def executemany(self, sql: str, seq):
        translated = _mysql_translate(sql)
        cur = self.cursor()
        cur.executemany(translated, seq)
        return cur

    def executescript(self, sql_script: str) -> None:
        """Run multiple DDL statements separated by ``;`` (SQLite parity).

        pymysql has no executescript, so we split + run one at a time.
        """
        translated = _mysql_translate(sql_script)
        cur = self._raw.cursor()  # raw cursor for DDL doesn't need dict
        for stmt in _split_statements(translated):
            if stmt.strip():
                cur.execute(stmt)
        # DDL is auto-committed in MySQL by default

    def fetchone(self):
        cur = self.cursor()
        return cur.fetchone()

    def fetchall(self):
        cur = self.cursor()
        return cur.fetchall()

    def commit(self) -> None:
        self._raw.commit()

    def rollback(self) -> None:
        self._raw.rollback()

    def close(self) -> None:
        try:
            self._raw.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


# ---------------------------------------------------------------------------
# Placeholder translation: SQLite '?' -> MySQL '%s'
# ---------------------------------------------------------------------------
import re

# Match '?' that is NOT inside a string literal (rough but works for DDL + DML
# used in this app; we never embed ? in literal strings).
_QMARK_RE = re.compile(r"\?")


def _mysql_translate(sql: str) -> str:
    """Replace SQLite '?' placeholders with MySQL '%s'."""
    if not sql:
        return sql
    # simple state machine: ignore '?' inside '...' or "..."
    out: list[str] = []
    in_single = False
    in_double = False
    in_backtick = False
    for ch in sql:
        if ch == "'" and not in_double and not in_backtick:
            in_single = not in_single
        elif ch == '"' and not in_single and not in_backtick:
            in_double = not in_double
        elif ch == "`" and not in_single and not in_double:
            in_backtick = not in_backtick
        if ch == "?" and not in_single and not in_double and not in_backtick:
            out.append("%s")
        else:
            out.append(ch)
    return "".join(out)


def _split_statements(sql: str) -> list[str]:
    """Split on ``;`` while respecting string literals and parens."""
    out: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    in_backtick = False
    parens = 0
    for ch in sql:
        if ch == "'" and not in_double and not in_backtick:
            in_single = not in_single
        elif ch == '"' and not in_single and not in_backtick:
            in_double = not in_double
        elif ch == "`" and not in_single and not in_double:
            in_backtick = not in_backtick
        elif ch == "(" and not in_single and not in_double and not in_backtick:
            parens += 1
        elif ch == ")" and not in_single and not in_double and not in_backtick:
            parens = max(0, parens - 1)
        if ch == ";" and not in_single and not in_double and not in_backtick and parens == 0:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


# ---------------------------------------------------------------------------
# MySQL connection pool
# ---------------------------------------------------------------------------
_mysql_pool = None
_mysql_pool_lock = threading.Lock()


def _get_mysql_pool():
    global _mysql_pool
    if _mysql_pool is not None:
        return _mysql_pool
    with _mysql_pool_lock:
        if _mysql_pool is not None:
            return _mysql_pool
        import pymysql
        from dbutils.pooled_db import PooledDB
        host = os.getenv("DB_HOST", "127.0.0.1")
        port = int(os.getenv("DB_PORT", "3306"))
        user = os.getenv("DB_USER", "autosu")
        password = os.getenv("DB_PASSWORD", "")
        database = os.getenv("DB_NAME", "autosu")
        pool_size = int(os.getenv("DB_POOL_SIZE", "10"))
        _mysql_pool = PooledDB(
            creator=pymysql,
            maxconnections=pool_size + 5,
            mincached=2,
            maxcached=pool_size,
            blocking=True,
            ping=1,  # ping before use
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            charset="utf8mb4",
            autocommit=False,
        )
        return _mysql_pool


# ---------------------------------------------------------------------------
# Public: get_connection
# ---------------------------------------------------------------------------
_local = threading.local()


def get_connection():
    """Return a per-thread connection with row-dict access.

    - SQLite: cached ``sqlite3.Connection`` (WAL, row_factory=Row).
    - MySQL: borrowed ``_MySQLConnection`` from the pool (DictCursor).
    """
    if DB_BACKEND == "mysql":
        cached = getattr(_local, "mysql_conn", None)
        if cached is not None:
            try:
                cached._raw.ping(reconnect=True)
                return cached
            except Exception:
                try:
                    cached.close()
                except Exception:
                    pass
                _local.mysql_conn = None
        pool = _get_mysql_pool()
        raw = pool.connection()
        cached = _MySQLConnection(raw, dict_cursor=True)
        _local.mysql_conn = cached
        return cached
    # ---- SQLite ----
    conn = getattr(_local, "conn", None)
    if conn is not None:
        return conn
    raw_conn = sqlite3.connect(
        str(DB_PATH),
        detect_types=sqlite3.PARSE_DECLTYPES,
        check_same_thread=False,
        timeout=30.0,
    )
    raw_conn.row_factory = sqlite3.Row
    raw_conn.execute("PRAGMA journal_mode=WAL")
    raw_conn.execute("PRAGMA foreign_keys=ON")
    raw_conn.execute("PRAGMA synchronous=NORMAL")
    raw_conn.execute("PRAGMA busy_timeout=30000")
    # Wrap with a tiny proxy that translates %s -> ? on the fly.
    # Some code paths in the app (e.g. api_tokens router) were written
    # for MySQL syntax with %s placeholders. SQLite expects ?.
    conn = _SQLiteProxy(raw_conn)
    _local.conn = conn
    return conn


class _SQLiteProxy:
    """Thin proxy around sqlite3.Connection that translates %s -> ? for execute().

    sqlite3.Connection's execute/executemany are read-only builtins, so we
    intercept them at the proxy layer.
    """

    __slots__ = ("_raw",)

    def __init__(self, raw: sqlite3.Connection) -> None:
        self._raw = raw

    def execute(self, sql, params=()):
        return self._raw.execute(_sqlite_qmark(sql), params)

    def executemany(self, sql, params_seq):
        return self._raw.executemany(_sqlite_qmark(sql), params_seq)

    def executescript(self, sql):
        return self._raw.executescript(sql)

    def commit(self):
        return self._raw.commit()

    def rollback(self):
        return self._raw.rollback()

    def close(self):
        return self._raw.close()

    def __getattr__(self, name):
        return getattr(self._raw, name)


def _sqlite_qmark(sql):
    """Convert MySQL-style %s placeholders to SQLite ? for SQLite backend.
    Ignores %s that appear inside string literals (single or double quoted).

    Verified by tests/test_placeholder_translation.py (19 cases including
    filenames with %, ?, ', ", JSON literals, Unicode, and modulo operators).
    """
    if not sql or "%s" not in sql:
        return sql
    out: list[str] = []
    in_s = False
    in_d = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if ch == "'" and not in_d:
            in_s = not in_s
            out.append(ch)
        elif ch == '"' and not in_s:
            in_d = not in_d
            out.append(ch)
        elif ch == "%" and not in_s and not in_d and i + 1 < len(sql) and sql[i + 1] == "s":
            out.append("?")
            i += 1  # skip the 's'
        else:
            out.append(ch)
        i += 1
    return "".join(out)


@contextmanager
def transaction() -> Iterator[Any]:
    """Context manager that wraps a write in a transaction."""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise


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
    account_status  TEXT NOT NULL DEFAULT 'approved',
    signup_source   TEXT NOT NULL DEFAULT 'local',
    approved_by     INTEGER NOT NULL DEFAULT 0,
    approved_at     TEXT NOT NULL DEFAULT '',
    status_updated_at TEXT NOT NULL DEFAULT '',
    approval_note   TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
-- idx_users_account_status added by _apply_migrations() after the column exists.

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
-- M11: indexes for retention sweep + gallery ordering by finished_at.
CREATE INDEX IF NOT EXISTS idx_jobs_finished ON jobs(finished_at);
CREATE INDEX IF NOT EXISTS idx_jobs_expired ON jobs(expired_at);

CREATE TABLE IF NOT EXISTS job_events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          TEXT NOT NULL,
    ts              TEXT NOT NULL,
    level           TEXT NOT NULL DEFAULT 'info',
    message         TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_events_job ON job_events(job_id, id);

CREATE TABLE IF NOT EXISTS notifications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    job_id          TEXT NOT NULL DEFAULT '',
    kind            TEXT NOT NULL DEFAULT 'info',
    title           TEXT NOT NULL,
    message         TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    read_at         TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_notifications_user_read
    ON notifications(user_id, read_at, id);
CREATE INDEX IF NOT EXISTS idx_notifications_user_id
    ON notifications(user_id, id);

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

-- M12: subtitle trim silence settings (per-user)
CREATE TABLE IF NOT EXISTS subtitle_trim_settings (
    user_id         INTEGER PRIMARY KEY,
    settings_json   TEXT NOT NULL DEFAULT '{}',
    created_at      TEXT NOT NULL DEFAULT '',
    updated_at      TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_subtitle_trim_updated
    ON subtitle_trim_settings(updated_at);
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
    account_status  VARCHAR(32) NOT NULL DEFAULT 'approved',
    signup_source   VARCHAR(32) NOT NULL DEFAULT 'local',
    approved_by     BIGINT NOT NULL DEFAULT 0,
    approved_at     VARCHAR(64) NOT NULL DEFAULT '',
    status_updated_at VARCHAR(64) NOT NULL DEFAULT '',
    approval_note   TEXT NULL,
    created_at      VARCHAR(64) NOT NULL,
    updated_at      VARCHAR(64) NOT NULL DEFAULT '',
    UNIQUE KEY uq_users_email (email)
    -- idx_users_account_status added by _apply_migrations() AFTER column exists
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
    KEY idx_jobs_finished (finished_at),
    KEY idx_jobs_expired (expired_at),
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

CREATE TABLE IF NOT EXISTS notifications (
    id              INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    job_id          VARCHAR(64) NOT NULL DEFAULT '',
    kind            VARCHAR(32) NOT NULL DEFAULT 'info',
    title           VARCHAR(255) NOT NULL,
    message         TEXT NOT NULL,
    created_at      VARCHAR(64) NOT NULL,
    read_at         VARCHAR(64) NOT NULL DEFAULT '',
    KEY idx_notifications_user_read (user_id, read_at, id),
    KEY idx_notifications_user_id (user_id, id),
    CONSTRAINT fk_notifications_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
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

-- M12: subtitle trim silence settings (per-user)
CREATE TABLE IF NOT EXISTS subtitle_trim_settings (
    user_id         INT NOT NULL PRIMARY KEY,
    settings_json   TEXT NOT NULL,
    created_at      VARCHAR(64) NOT NULL DEFAULT '',
    updated_at      VARCHAR(64) NOT NULL DEFAULT '',
    INDEX idx_subtitle_trim_user (user_id),
    CONSTRAINT fk_subtitle_trim_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""


# Idempotent column migrations — table, column, type (backend-specific syntax).
# M12 (2026-08-30): membership approval workflow columns + subtitle trim table.
_MIGRATIONS_SQLITE: tuple[tuple[str, str, str], ...] = (
    # account_status: approved/pending/rejected/disabled
    ("users", "account_status", "TEXT NOT NULL DEFAULT 'approved'"),
    # signup_source: local/guest
    ("users", "signup_source", "TEXT NOT NULL DEFAULT 'local'"),
    # approved_by: admin user_id who approved (0 if pending/never approved)
    ("users", "approved_by", "INTEGER NOT NULL DEFAULT 0"),
    # approved_at: ISO timestamp of approval
    ("users", "approved_at", "TEXT NOT NULL DEFAULT ''"),
    # status_updated_at: last status change
    ("users", "status_updated_at", "TEXT NOT NULL DEFAULT ''"),
    # approval_note: free-text from admin
    ("users", "approval_note", "TEXT NOT NULL DEFAULT ''"),
)
_MIGRATIONS_MYSQL: tuple[tuple[str, str, str], ...] = (
    ("users", "account_status", "VARCHAR(32) NOT NULL DEFAULT 'approved'"),
    ("users", "signup_source", "VARCHAR(32) NOT NULL DEFAULT 'local'"),
    ("users", "approved_by", "BIGINT NOT NULL DEFAULT 0"),
    ("users", "approved_at", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("users", "status_updated_at", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("users", "approval_note", "TEXT NULL"),
)

# Indexes that depend on the columns above — created AFTER the columns exist.
_MIGRATION_INDEXES_SQLITE: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_users_account_status ON users(account_status)",
)
_MIGRATION_INDEXES_MYSQL: tuple[str, ...] = (
    "KEY idx_users_account_status (account_status)",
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
    # Indexes that depend on the migrated columns — run AFTER columns exist.
    migration_indexes = (
        _MIGRATION_INDEXES_SQLITE if DB_BACKEND == "sqlite" else _MIGRATION_INDEXES_MYSQL
    )
    for idx_sql in migration_indexes:
        try:
            conn.execute(idx_sql)
            conn.commit()
        except Exception:
            pass


def init_schema() -> None:
    """Create all tables + indexes. Idempotent — safe to call on every startup."""
    conn = get_connection()
    schema = SCHEMA_SQL_SQLITE if DB_BACKEND == "sqlite" else SCHEMA_SQL_MYSQL
    if hasattr(conn, "executescript"):
        conn.executescript(schema)
    else:
        for stmt in _split_statements(schema):
            if stmt.strip():
                conn.execute(stmt)
    _apply_migrations(conn)


# ---------------------------------------------------------------------------
# JSON helpers (both backends store JSON as TEXT)
# ---------------------------------------------------------------------------
def jload(value: Any, default: Any = None) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def jdump(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        return ""


def row_to_dict(row) -> dict[str, Any] | None:
    """Normalize a row to a dict (works for sqlite3.Row, dict, or None)."""
    if row is None:
        return None
    if isinstance(row, dict):
        return dict(row)
    if isinstance(row, sqlite3.Row):
        return {key: row[key] for key in row.keys()}
    # Fallback: try dict()
    try:
        return dict(row)
    except Exception:
        return None


__all__ = [
    "get_connection",
    "transaction",
    "init_schema",
    "jload",
    "jdump",
    "row_to_dict",
    "DB_BACKEND",
    "_utc_now",
]
