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

    For MySQL, we commit any pending transaction before returning to ensure
    readers see the latest committed data (avoids stale REPEATABLE READ
    snapshots from the per-thread connection cache).
    """
    if DB_BACKEND == "mysql":
        cached = getattr(_local, "mysql_conn", None)
        if cached is not None:
            try:
                cached._raw.ping(reconnect=True)
                # Force fresh read snapshot
                try:
                    cached.commit()
                except Exception:
                    pass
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
        # Force fresh read snapshot on new connections too
        try:
            cached.commit()
        except Exception:
            pass
        _local.mysql_conn = cached
        return cached
    # ---- SQLite ----
    conn = getattr(_local, "conn", None)
    if conn is not None:
        return conn
    conn = sqlite3.connect(
        str(DB_PATH),
        detect_types=sqlite3.PARSE_DECLTYPES,
        check_same_thread=False,
        timeout=30.0,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")
    _local.conn = conn
    return conn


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

ALTER TABLE jobs ADD COLUMN batch_id TEXT NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS idx_jobs_batch ON jobs(batch_id);
CREATE INDEX IF NOT EXISTS idx_jobs_user_created ON jobs(user_id, created_at);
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
                    "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?",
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
    conn = get_connection()
    schema = SCHEMA_SQL_SQLITE if DB_BACKEND == "sqlite" else SCHEMA_SQL_MYSQL
    # Use statement-by-statement execution with try/except so that re-running
    # an ALTER TABLE ... ADD COLUMN against a column that already exists
    # doesn't crash the app. SQLite's executescript has no per-statement
    # error handling, so we go through _split_statements for both backends.
    for stmt in _split_statements(schema):
        s = stmt.strip()
        if not s:
            continue
        try:
            conn.execute(s)
        except Exception as exc:
            # Swallow only the "already exists" class of errors.
            msg = str(exc).lower()
            if (
                "duplicate column" in msg
                or "already exists" in msg
                or "duplicate key" in msg  # CREATE INDEX IF NOT EXISTS races
            ):
                continue
            raise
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


def query_all(sql: str, args: tuple | list = ()) -> list[dict[str, Any]]:
    """Execute a SELECT and return all rows as list of dicts (auto-handles backend)."""
    conn = get_connection()
    try:
        cur = conn.execute(_adapt_sql(sql), tuple(args))
        rows = cur.fetchall()
        return [row_to_dict(r) for r in rows if r is not None]
    finally:
        try:
            conn.close()
        except Exception:
            pass


def query_one(sql: str, args: tuple | list = ()) -> dict[str, Any] | None:
    """Execute a SELECT and return the first row as dict (or None)."""
    rows = query_all(sql, args)
    return rows[0] if rows else None


def _adapt_sql(query: str) -> str:
    """Translate ? placeholders to %s for MySQL."""
    if DB_BACKEND == "mysql":
        return query.replace("?", "%s")
    return query


__all__ = [
    "get_connection",
    "transaction",
    "init_schema",
    "jload",
    "jdump",
    "row_to_dict",
    "query_all",
    "query_one",
    "DB_BACKEND",
    "_utc_now",
]
