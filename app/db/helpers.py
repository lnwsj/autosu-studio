"""
AutoSu Studio — Database query helpers.

Convenience wrappers around ``get_connection()`` that:
- Translate ``?`` placeholders for MySQL
- Convert rows to plain dicts (works for sqlite3.Row, dict, or None)
- Auto-handle backend differences

Use ``query_all(sql, args)`` for SELECT, ``query_one(sql, args)`` for SELECT-1.
For writes, prefer ``transaction()`` context manager.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .connection import DB_BACKEND, _adapt_sql, get_connection, release_connection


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


# ---------------------------------------------------------------------------
# Row + query helpers
# ---------------------------------------------------------------------------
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
        # Release per-thread cache so the next query gets a fresh connection.
        # (Don't keep the closed conn in cache — would break the next query.)
        release_connection()


def query_one(sql: str, args: tuple | list = ()) -> dict[str, Any] | None:
    """Execute a SELECT and return the first row as dict (or None)."""
    rows = query_all(sql, args)
    return rows[0] if rows else None
