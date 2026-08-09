"""Database helpers — MySQL verification + SQLite for unit tests.

REG-6: MySQL column is `output_zip_path` NOT `total_zip_path`
REG-7: there is NO `job_outputs` table (clear fields in `jobs`, don't DELETE)

Usage:
    from tests.helpers.db import mysql_conn, assert_mysql_schema

    def test_mysql_output_zip_path():
        conn = mysql_conn()  # skipped if AUTOSU_DATABASE_URL not set
        with conn.cursor() as cur:
            cur.execute("SHOW COLUMNS FROM jobs LIKE 'output_zip_path'")
            assert cur.fetchone() is not None
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Optional

import pytest


def mysql_conn():
    """Create a MySQL connection from env. Skips if not set."""
    url = os.environ.get("AUTOSU_DATABASE_URL", "")
    if not url:
        pytest.skip("AUTOSU_DATABASE_URL not set")
    try:
        import pymysql
    except ImportError:
        pytest.skip("pymysql not installed")
    # mysql+pymysql://user:pass@host:port/db → pymysql.connect kwargs
    # Strip scheme
    if "://" in url:
        url = url.split("://", 1)[1]
    user_pass, host_db = url.split("@", 1)
    user, password = user_pass.split(":", 1)
    host_port, db = host_db.split("/", 1)
    host, port = host_port.split(":", 1)
    return pymysql.connect(
        host=host,
        port=int(port),
        user=user,
        password=password,
        database=db,
        autocommit=True,
    )


@contextmanager
def mysql_cursor():
    """Context manager for MySQL cursor."""
    conn = mysql_conn()
    try:
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.close()


def assert_mysql_column_exists(table: str, column: str):
    """Assert a column exists in MySQL (REG-6 verification)."""
    with mysql_cursor() as cur:
        cur.execute(f"SHOW COLUMNS FROM {table} LIKE %s", (column,))
        row = cur.fetchone()
        assert row is not None, f"MySQL: {table}.{column} does not exist"


def assert_mysql_table_not_exists(table: str):
    """Assert a table does NOT exist in MySQL (REG-7 verification)."""
    with mysql_cursor() as cur:
        cur.execute(
            "SELECT TABLE_NAME FROM information_schema.tables "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
            (table,),
        )
        row = cur.fetchone()
        assert row is None, f"MySQL: {table} exists but should not"


# -----------------------------------------------------------------------------
# Local SQLite for fast L1 unit tests
# -----------------------------------------------------------------------------

def in_memory_sqlite() -> sqlite3.Connection:
    """Fresh in-memory SQLite for unit tests."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    return conn
