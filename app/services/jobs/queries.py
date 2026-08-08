"""Job statistics — read-only aggregations for dashboards.

Public API:
- ``count_jobs()`` — total job count
- ``count_by_status()`` — dict of status → count
- ``user_dashboard_stats(user_id)`` — per-user stats
- ``admin_dashboard_stats()`` — global admin stats
"""
from __future__ import annotations

from typing import Any

from ...db import get_connection, jload


# ---------------------------------------------------------------------------
# Aggregates
# ---------------------------------------------------------------------------
def count_jobs() -> int:
    conn = get_connection()
    row = conn.execute("SELECT COUNT(*) AS c FROM jobs").fetchone()
    return int(row["c"]) if row else 0


def count_by_status() -> dict[str, int]:
    conn = get_connection()
    rows = conn.execute("SELECT status, COUNT(*) AS c FROM jobs GROUP BY status").fetchall()
    return {str(r["status"]): int(r["c"]) for r in rows}


def user_dashboard_stats(user_id: int) -> dict[str, Any]:
    conn = get_connection()
    # Status counts for this user
    rows = conn.execute(
        "SELECT status, COUNT(*) AS c FROM jobs WHERE user_id = ? GROUP BY status",
        (user_id,),
    ).fetchall()
    by_status = {str(r["status"]): int(r["c"]) for r in rows}
    total = sum(by_status.values())
    done = by_status.get("done", 0)
    error = by_status.get("error", 0)
    # Output bytes total
    out = conn.execute(
        "SELECT COALESCE(SUM(total_output_bytes), 0) AS b FROM jobs "
        "WHERE user_id = ? AND status = 'done'",
        (user_id,),
    ).fetchone()
    total_bytes = int(out["b"]) if out else 0
    # Last 5 jobs
    last = conn.execute(
        "SELECT id, input_filename, status, created_at, finished_at "
        "FROM jobs WHERE user_id = ? ORDER BY created_at DESC LIMIT 5",
        (user_id,),
    ).fetchall()
    return {
        "user_id": user_id,
        "total_jobs": total,
        "total_done": done,
        "total_error": error,
        "total_pending": by_status.get("pending", 0),
        "total_running": by_status.get("running", 0),
        "total_cancelled": by_status.get("cancelled", 0),
        "total_output_bytes": total_bytes,
        "by_status": by_status,
        "recent_jobs": [
            {
                "id": str(r["id"]),
                "filename": str(r["input_filename"]),
                "status": str(r["status"]),
                "created_at": str(r["created_at"]),
                "finished_at": str(r["finished_at"] or ""),
            }
            for r in last
        ],
    }


def admin_dashboard_stats() -> dict[str, Any]:
    conn = get_connection()
    # Global status counts
    rows = conn.execute("SELECT status, COUNT(*) AS c FROM jobs GROUP BY status").fetchall()
    by_status = {str(r["status"]): int(r["c"]) for r in rows}
    total = sum(by_status.values())
    # Output bytes total
    out = conn.execute(
        "SELECT COALESCE(SUM(total_output_bytes), 0) AS b FROM jobs WHERE status = 'done'"
    ).fetchone()
    total_bytes = int(out["b"]) if out else 0
    # Top users by job count
    top = conn.execute(
        "SELECT user_id, COUNT(*) AS c FROM jobs GROUP BY user_id ORDER BY c DESC LIMIT 10"
    ).fetchall()
    top_users = [{"user_id": int(r["user_id"]), "count": int(r["c"])} for r in top]
    # Recent 10 jobs
    last = conn.execute(
        "SELECT id, user_id, input_filename, status, created_at FROM jobs "
        "ORDER BY created_at DESC LIMIT 10"
    ).fetchall()
    return {
        "total_jobs": total,
        "by_status": by_status,
        "total_output_bytes": total_bytes,
        "top_users": top_users,
        "recent_jobs": [
            {
                "id": str(r["id"]),
                "user_id": int(r["user_id"]),
                "filename": str(r["input_filename"]),
                "status": str(r["status"]),
                "created_at": str(r["created_at"]),
            }
            for r in last
        ],
    }
