"""
AutoSu Studio — Database package.

Public API re-exports (preserves the old ``app.db`` flat module API):

Connection:
- ``get_connection()`` — per-thread connection (sqlite3 or pymysql)
- ``transaction()``    — context manager for write transactions
- ``DB_BACKEND``      — ``"sqlite"`` or ``"mysql"``

Schema:
- ``init_schema()``   — create tables + run migrations (idempotent)

JSON helpers:
- ``jload(value)``    — parse JSON column to dict/list
- ``jdump(value)``    — serialize dict/list to compact JSON string

Query helpers:
- ``row_to_dict(row)``        — normalize sqlite3.Row / dict → dict
- ``query_all(sql, args)``    — SELECT returning list of dicts
- ``query_one(sql, args)``    — SELECT returning single dict (or None)

Internal:
- ``_utc_now()``              — UTC ISO-8601 timestamp

Callers should import from ``app.db`` (e.g. ``from app.db import get_connection``).
Internal modules (e.g. ``_MySQLConnection``) live in ``app.db.connection``.
"""
from .connection import (
    DB_BACKEND,
    get_connection,
    release_connection,
    transaction,
)
from .helpers import (
    _split_statements,
    jdump,
    jload,
    query_all,
    query_one,
    row_to_dict,
)
from .schema import (
    _utc_now,
    init_schema,
)

__all__ = [
    # connection
    "DB_BACKEND",
    "get_connection",
    "release_connection",
    "transaction",
    # schema
    "init_schema",
    "_utc_now",
    # json
    "jload",
    "jdump",
    # query
    "row_to_dict",
    "query_all",
    "query_one",
    # internal (used by timeline router for its own schema)
    "_split_statements",
]
