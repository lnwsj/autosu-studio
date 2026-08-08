"""Job worker — stale-job recovery (called once on startup)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..db import get_connection
from ..services import job_service


def recover_stale_jobs(stale_minutes: int = 30) -> list[str]:
    """Mark long-running 'running' jobs as 'error' so the worker can pick them up cleanly.

    Called once at app startup. Returns list of recovered job_ids.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=stale_minutes)).isoformat()
    conn = get_connection()
    rows = conn.execute(
        "SELECT id FROM jobs WHERE status = 'running' "
        "AND (started_at = '' OR started_at < ?)",
        (cutoff,),
    ).fetchall()
    recovered: list[str] = []
    for r in rows:
        job_id = str(r["id"])
        try:
            job_service.fail_job(
                job_id, error=f"Recovered: stale 'running' job (>{stale_minutes}min)"
            )
            recovered.append(job_id)
        except Exception:
            pass
    return recovered
