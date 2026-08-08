"""Database connection layer: backends, MySQL wrapper, connection pool.

Public API re-exported from ``app.db`` — see ``__init__.py``.
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterator

from ..config import DB_PATH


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
        from .helpers import _split_statements  # lazy: avoid circular import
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




def _adapt_sql(query: str) -> str:
    """Translate ? placeholders to %s for MySQL (cheap shortcut path)."""
    if DB_BACKEND == "mysql":
        return query.replace("?", "%s")
    return query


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
# Public: get_connection / transaction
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


def release_connection() -> None:
    """Release the per-thread cached connection after use.

    - SQLite: close the file connection and clear the cache (so the next
      ``get_connection()`` re-opens a fresh one). Required because
      ``query_all/query_one`` close on finally — if we keep the closed
      connection in the cache, subsequent queries will fail with
      "Cannot operate on a closed database".
    - MySQL: the connection is borrowed from a PooledDB; ``close()`` returns
      it to the pool. We clear our per-thread handle so the next
      ``get_connection()`` borrows a fresh connection (avoids stale
      REPEATABLE READ snapshots).
    """
    if DB_BACKEND == "mysql":
        cached = getattr(_local, "mysql_conn", None)
        if cached is not None:
            try:
                cached.close()
            except Exception:
                pass
            _local.mysql_conn = None
    else:
        conn = getattr(_local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            _local.conn = None
