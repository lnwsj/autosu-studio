"""Job lifecycle — worker-driven operations.

Public API:
- ``claim_pending_job()`` — atomically claim oldest pending job for processing
- ``update_progress(pct, msg)`` — write progress + emit event
- ``append_event(msg)`` / ``append_events_batch(messages)`` — emit events
- ``complete_job(...)`` — mark done, persist outputs
- ``fail_job(error)`` — mark failed
- ``cancel_job(user_id)`` / ``delete_job(user_id)`` / ``bulk_delete_jobs``
- ``rerun_job(user_id)`` — clone a job with status=pending
"""
from __future__ import annotations

import json
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from ...config import OUTPUT_DIR
from ...db import _utc_now, get_connection, jload, jdump, transaction
from ...models.job import JobOut
from .repository import _row_to_job, get_job, get_job_any


# ---------------------------------------------------------------------------
# Claim (worker entry point)
# ---------------------------------------------------------------------------
def claim_pending_job() -> dict | None:
    """Atomically claim the oldest pending job. Returns the row dict or None."""
    now = _utc_now()
    with transaction() as conn:
        row = conn.execute(
            "SELECT * FROM jobs WHERE status = 'pending' "
            "ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        conn.execute(
            "UPDATE jobs SET status = 'running', started_at = ?, updated_at = ? "
            "WHERE id = ? AND status = 'pending'",
            (now, now, row["id"]),
        )
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'info', ?)",
            (row["id"], now, f"Job claimed by worker"),
        )
    return get_job_any(row["id"])


# ---------------------------------------------------------------------------
# Progress + events
# ---------------------------------------------------------------------------
def update_progress(job_id: str, *, pct: int, msg: str) -> None:
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "UPDATE jobs SET progress_pct = ?, progress_msg = ?, updated_at = ? WHERE id = ?",
            (max(0, min(100, int(pct))), msg[:512], now, job_id),
        )


def append_event(job_id: str, message: str, level: str = "info") -> None:
    with transaction() as conn:
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, ?, ?)",
            (job_id, _utc_now(), level, message[:1024]),
        )


def append_events_batch(job_id: str, messages: list[str], level: str = "info") -> None:
    """Append many events in one transaction (huge speedup vs one-per-call)."""
    if not messages:
        return
    now = _utc_now()
    rows = [(job_id, now, level, m[:1024]) for m in messages]
    with transaction() as conn:
        conn.executemany(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, ?, ?)",
            rows,
        )


# ---------------------------------------------------------------------------
# Complete / fail
# ---------------------------------------------------------------------------
def complete_job(
    job_id: str,
    *,
    output_paths: list[str] | None = None,
    output_zip_path: str = "",
    total_output_bytes: int = 0,
) -> None:
    now = _utc_now()
    out = output_paths or []
    with transaction() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'done', progress_pct = 100, progress_msg = ?, "
            "output_paths = ?, output_zip_path = ?, total_outputs = ?, "
            "total_output_bytes = ?, finished_at = ?, updated_at = ? "
            "WHERE id = ?",
            ("done", jdump(out), output_zip_path, len(out), total_output_bytes, now, now, job_id),
        )
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'info', ?)",
            (job_id, now, f"Job done: {len(out)} outputs ({total_output_bytes} bytes)"),
        )
    _update_parent_batch_stats(job_id)


def fail_job(job_id: str, *, error: str) -> None:
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'error', error = ?, finished_at = ?, updated_at = ? WHERE id = ?",
            (error[:2048], now, now, job_id),
        )
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'error', ?)",
            (job_id, now, f"Job failed: {error[:500]}"),
        )
    _update_parent_batch_stats(job_id)


def _update_parent_batch_stats(job_id: str) -> None:
    """Recompute parent batch's completed/error counts."""
    conn = get_connection()
    row = conn.execute("SELECT batch_id FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row or not row.get("batch_id"):
        return
    batch_id = row["batch_id"]
    counts = conn.execute(
        "SELECT status, COUNT(*) AS c FROM jobs WHERE batch_id = ? GROUP BY status",
        (batch_id,),
    ).fetchall()
    done = errored = 0
    for r in counts:
        if r["status"] == "done":
            done = int(r["c"])
        elif r["status"] == "error":
            errored = int(r["c"])
    total = done + errored + sum(int(r["c"]) for r in counts if r["status"] not in ("done", "error"))
    status = "done" if total > 0 and (done + errored) == total else "running"
    with transaction() as conn:
        conn.execute(
            "UPDATE batches SET completed_jobs = ?, error_jobs = ?, status = ? WHERE id = ?",
            (done, errored, status, batch_id),
        )


# ---------------------------------------------------------------------------
# User actions: cancel, delete, rerun
# ---------------------------------------------------------------------------
def cancel_job(job_id: str, *, user_id: int) -> bool:
    now = _utc_now()
    with transaction() as conn:
        cur = conn.execute(
            "UPDATE jobs SET status = 'cancelled', finished_at = ?, updated_at = ? "
            "WHERE id = ? AND user_id = ? AND status IN ('pending', 'running')",
            (now, now, job_id, user_id),
        )
    return cur.rowcount > 0


def delete_job(job_id: str, *, user_id: int) -> tuple[bool, bool]:
    """Delete a job and its output files. Returns (deleted_from_db, files_removed)."""
    conn = get_connection()
    row = conn.execute(
        "SELECT output_paths FROM jobs WHERE id = ? AND user_id = ?",
        (job_id, user_id),
    ).fetchone()
    if not row:
        return (False, False)
    files_removed = False
    for p in jload(row["output_paths"] or "[]", default=[]):
        try:
            if p and Path(p).exists():
                Path(p).unlink()
                files_removed = True
        except Exception:
            pass
    with transaction() as conn:
        conn.execute("DELETE FROM job_events WHERE job_id = ?", (job_id,))
        cur = conn.execute("DELETE FROM jobs WHERE id = ? AND user_id = ?", (job_id, user_id))
    return (cur.rowcount > 0, files_removed)


def bulk_delete_jobs(job_ids: list[str], *, user_id: int) -> tuple[int, int]:
    """Bulk delete. Returns (db_deleted_count, file_removed_count)."""
    db_count = 0
    file_count = 0
    for jid in job_ids:
        db, f = delete_job(jid, user_id=user_id)
        if db:
            db_count += 1
        if f:
            file_count += 1
    return (db_count, file_count)


def rerun_job(job_id: str, *, user_id: int) -> JobOut | None:
    """Clone a finished job with status=pending (worker will re-process)."""
    old = get_job(job_id, user_id=user_id)
    if not old:
        return None
    new_id = str(uuid.uuid4())
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO jobs (id, user_id, mode, status, input_path, input_filename, "
            "input_size, settings_json, batch_id, client_ip, created_at) "
            "VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?)",
            (new_id, old.user_id, old.mode, old.input_path, old.input_filename,
             old.input_size, jdump(old.settings.model_dump() if hasattr(old.settings, "model_dump") else {}),
             old.batch_id, "", now),
        )
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'info', ?)",
            (new_id, now, f"Rerun of {job_id[:8]} ({old.input_filename})"),
        )
    return get_job(new_id, user_id=user_id)
