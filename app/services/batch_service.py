"""Batch service — group multiple jobs for bulk operations."""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Optional

from ..db import jdump, jload, transaction


def create_batch(
    user_id: int,
    name: str = "",
    settings: dict | None = None,
) -> str:
    """Create a new batch (initial state, no jobs yet). Returns batch_id."""
    batch_id = str(uuid.uuid4())
    now = datetime.now().isoformat()
    settings_json = json.dumps(settings or {})
    with transaction() as conn:
        conn.execute(
            "INSERT INTO batches (id, user_id, name, settings_json, total_jobs, "
            "completed_jobs, error_jobs, status, created_at) "
            "VALUES (?, ?, ?, ?, 0, 0, 0, 'pending', ?)",
            (batch_id, user_id, name, settings_json, now),
        )
    return batch_id


def get_batch(batch_id: str, user_id: int) -> Optional[dict]:
    """Get batch by id (verify ownership)."""
    from ..db import query_one

    return query_one(
        "SELECT * FROM batches WHERE id = ? AND user_id = ?",
        (batch_id, user_id),
    )


def list_batches(
    user_id: int,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    """List user's batches (newest first)."""
    from ..db import query_all, query_one

    rows = query_all(
        "SELECT * FROM batches WHERE user_id = ? "
        "ORDER BY created_at DESC LIMIT ? OFFSET ?",
        (user_id, limit, offset),
    )
    total = query_one(
        "SELECT COUNT(*) AS c FROM batches WHERE user_id = ?", (user_id,)
    )["c"]
    return rows, total


def update_batch_stats(batch_id: str) -> None:
    """Recalculate completed/error/total from jobs table. Call after job done/error."""
    from ..db import query_one

    row = query_one(
        "SELECT "
        "  COUNT(*) AS total, "
        "  SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS completed, "
        "  SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS errors "
        "FROM jobs WHERE batch_id = ?",
        (batch_id,),
    )
    total = int(row["total"] or 0)
    completed = int(row["completed"] or 0)
    errors = int(row["errors"] or 0)

    # Compute new status
    if total == 0:
        new_status = "pending"
    elif completed + errors >= total:
        new_status = "done" if errors == 0 else ("partial" if completed > 0 else "error")
    else:
        new_status = "running"

    with transaction() as conn:
        conn.execute(
            "UPDATE batches SET total_jobs = ?, completed_jobs = ?, error_jobs = ?, "
            "status = ?, finished_at = ? WHERE id = ?",
            (
                total,
                completed,
                errors,
                new_status,
                datetime.now().isoformat() if new_status in ("done", "error", "partial") else "",
                batch_id,
            ),
        )


def delete_batch(batch_id: str, user_id: int) -> bool:
    """Delete batch (cascades to jobs.batch_id; jobs themselves NOT deleted)."""
    with transaction() as conn:
        cur = conn.execute(
            "DELETE FROM batches WHERE id = ? AND user_id = ?",
            (batch_id, user_id),
        )
        return cur.rowcount > 0
