"""Migrate data from SQLite (autosu.db) to MySQL.

Idempotent — re-runs are safe. Maps SQLite row dicts to MySQL columns
and re-inserts them. Resets AUTO_INCREMENT so IDs stay stable.

Usage:
    python scripts/migrate_sqlite_to_mysql.py
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

# Force MySQL backend
os.environ["DB_BACKEND"] = "mysql"

# Add project root to path so we can import the app
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pymysql  # noqa: E402

from app.db import DB_BACKEND, get_connection, init_schema  # noqa: E402

SQLITE_PATH = ROOT / "data" / "autosu.db"


def _sqlite_conn() -> sqlite3.Connection:
    if not SQLITE_PATH.exists():
        raise SystemExit(f"SQLite file not found: {SQLITE_PATH}")
    c = sqlite3.connect(str(SQLITE_PATH))
    c.row_factory = sqlite3.Row
    return c


def _truncate_mysql_table(conn, table: str) -> None:
    """Clear MySQL table + reset AUTO_INCREMENT."""
    cur = conn.cursor()
    cur.execute(f"DELETE FROM {table}")
    cur.execute(f"ALTER TABLE {table} AUTO_INCREMENT = 1")
    conn.commit()


def migrate() -> None:
    if DB_BACKEND != "mysql":
        raise SystemExit(
            f"DB_BACKEND must be 'mysql' to run this migration (got: {DB_BACKEND})"
        )

    print("== Ensure MySQL schema ==")
    init_schema()
    print("OK")

    scon = _sqlite_conn()

    # ---- USERS ----
    print("\n== Migrate users ==")
    users = [dict(r) for r in scon.execute("SELECT * FROM users ORDER BY id").fetchall()]
    print(f"  found {len(users)} users")
    if users:
        mcon = get_connection()
        _truncate_mysql_table(mcon, "users")
        mcur = mcon.cursor()
        mcur.executemany(
            """INSERT INTO users
               (id, email, password_hash, display_name, role, plan, status,
                created_at, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    r["id"], r["email"], r["password_hash"], r.get("display_name", ""),
                    r.get("role", "user"), r.get("plan", "free"), r.get("status", "active"),
                    r["created_at"], r.get("updated_at", ""),
                )
                for r in users
            ],
        )
        mcon.commit()
        # Reset AUTO_INCREMENT to max+1
        mcur.execute("SELECT COALESCE(MAX(id), 0) AS m FROM users")
        mx = mcur.fetchone()["m"]
        mcur.execute(f"ALTER TABLE users AUTO_INCREMENT = {int(mx) + 1}")
        mcon.commit()
        print(f"  inserted {len(users)}")

    # ---- REFRESH_TOKENS ----
    print("\n== Migrate refresh_tokens ==")
    rts = [dict(r) for r in scon.execute("SELECT * FROM refresh_tokens ORDER BY id").fetchall()]
    print(f"  found {len(rts)} refresh tokens")
    if rts:
        mcon = get_connection()
        _truncate_mysql_table(mcon, "refresh_tokens")
        mcur = mcon.cursor()
        mcur.executemany(
            """INSERT INTO refresh_tokens
               (id, user_id, token_hash, expires_at, created_at, last_used_at)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            [
                (
                    r["id"], r["user_id"], r["token_hash"], r["expires_at"],
                    r["created_at"], r.get("last_used_at", ""),
                )
                for r in rts
            ],
        )
        mcon.commit()
        mcur.execute("SELECT COALESCE(MAX(id), 0) AS m FROM refresh_tokens")
        mx = mcur.fetchone()["m"]
        mcur.execute(f"ALTER TABLE refresh_tokens AUTO_INCREMENT = {int(mx) + 1}")
        mcon.commit()
        print(f"  inserted {len(rts)}")

    # ---- JOBS ----
    print("\n== Migrate jobs ==")
    jobs = [dict(r) for r in scon.execute("SELECT * FROM jobs ORDER BY created_at").fetchall()]
    print(f"  found {len(jobs)} jobs")
    if jobs:
        mcon = get_connection()
        _truncate_mysql_table(mcon, "jobs")
        mcur = mcon.cursor()
        mcur.executemany(
            """INSERT INTO jobs
               (id, user_id, mode, status, input_path, input_filename, input_size,
                settings_json, progress_pct, progress_msg, error, output_paths,
                output_zip_path, total_outputs, total_output_bytes,
                created_at, updated_at, started_at, finished_at, expired_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    r["id"], r["user_id"], r.get("mode", "autosu_only"),
                    r.get("status", "pending"),
                    r.get("input_path", ""), r.get("input_filename", ""),
                    int(r.get("input_size", 0) or 0),
                    r.get("settings_json", "{}"),
                    int(r.get("progress_pct", 0) or 0),
                    r.get("progress_msg", ""), r.get("error", ""),
                    r.get("output_paths", "[]"),
                    r.get("output_zip_path", ""),
                    int(r.get("total_outputs", 0) or 0),
                    int(r.get("total_output_bytes", 0) or 0),
                    r["created_at"], r.get("updated_at", ""),
                    r.get("started_at", ""), r.get("finished_at", ""),
                    r.get("expired_at", ""),
                )
                for r in jobs
            ],
        )
        mcon.commit()
        print(f"  inserted {len(jobs)}")

    # ---- JOB_EVENTS ----
    print("\n== Migrate job_events ==")
    evs = [dict(r) for r in scon.execute("SELECT * FROM job_events ORDER BY id").fetchall()]
    print(f"  found {len(evs)} job events")
    if evs:
        mcon = get_connection()
        _truncate_mysql_table(mcon, "job_events")
        mcur = mcon.cursor()
        mcur.executemany(
            """INSERT INTO job_events (id, job_id, ts, level, message)
               VALUES (%s, %s, %s, %s, %s)""",
            [
                (r["id"], r["job_id"], r["ts"], r.get("level", "info"), r["message"])
                for r in evs
            ],
        )
        mcon.commit()
        mcur.execute("SELECT COALESCE(MAX(id), 0) AS m FROM job_events")
        mx = mcur.fetchone()["m"]
        mcur.execute(f"ALTER TABLE job_events AUTO_INCREMENT = {int(mx) + 1}")
        mcon.commit()
        print(f"  inserted {len(evs)}")

    # ---- API_TOKENS ----
    print("\n== Migrate api_tokens ==")
    ats = [dict(r) for r in scon.execute("SELECT * FROM api_tokens ORDER BY id").fetchall()]
    print(f"  found {len(ats)} api tokens")
    if ats:
        mcon = get_connection()
        _truncate_mysql_table(mcon, "api_tokens")
        mcur = mcon.cursor()
        mcur.executemany(
            """INSERT INTO api_tokens
               (id, user_id, name, token_hash, token_prefix, created_at, last_used_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    r["id"], r["user_id"], r["name"], r["token_hash"], r["token_prefix"],
                    r["created_at"], r.get("last_used_at", ""),
                )
                for r in ats
            ],
        )
        mcon.commit()
        mcur.execute("SELECT COALESCE(MAX(id), 0) AS m FROM api_tokens")
        mx = mcur.fetchone()["m"]
        mcur.execute(f"ALTER TABLE api_tokens AUTO_INCREMENT = {int(mx) + 1}")
        mcon.commit()
        print(f"  inserted {len(ats)}")

    # ---- VERIFY ----
    print("\n== Verification ==")
    mcon = get_connection()
    mcur = mcon.cursor()
    for table in ("users", "refresh_tokens", "jobs", "job_events", "api_tokens"):
        mcur.execute(f"SELECT COUNT(*) AS c FROM {table}")
        c = mcur.fetchone()["c"]
        print(f"  {table}: {c} rows")

    print("\nMIGRATION COMPLETE")


if __name__ == "__main__":
    migrate()
