"""Retention sweep worker.

Deletes:
  - Outputs (MP4s) older than `output_retention_minutes` (default 24h).
  - Inputs (uploaded source videos) older than `input_retention_hours`
    (default 0 = never).

Run periodically (e.g. from a cron, or via the lifespan startup hook).
The worker is safe to run multiple times — the DELETE statements are
idempotent (a missing file is a no-op).
"""
from __future__ import annotations

import logging
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import DATA_DIR, OUTPUT_DIR, UPLOAD_DIR, settings
from ..db import get_connection


logger = logging.getLogger("autosu.retention")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(s: str) -> datetime | None:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def sweep_outputs(*, dry_run: bool = False) -> dict:
    """Delete output files older than `output_retention_minutes`.

    Returns a summary: {"deleted": int, "freed_bytes": int, "skipped": int}.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.output_retention_minutes)
    deleted = 0
    freed = 0
    skipped = 0
    if not OUTPUT_DIR.exists():
        return {"deleted": 0, "freed_bytes": 0, "skipped": 0}
    # Walk every per-user output dir. Anything older than `cutoff` is
    # deleted along with its job record.
    for user_dir in OUTPUT_DIR.iterdir():
        if not user_dir.is_dir():
            continue
        for job_dir in user_dir.iterdir():
            if not job_dir.is_dir():
                continue
            try:
                mtime = datetime.fromtimestamp(job_dir.stat().st_mtime, tz=timezone.utc)
            except Exception:
                skipped += 1
                continue
            if mtime >= cutoff:
                skipped += 1
                continue
            # Compute freed bytes before deletion.
            size = 0
            try:
                for p in job_dir.rglob("*"):
                    if p.is_file():
                        size += p.stat().st_size
            except Exception:
                pass
            if dry_run:
                deleted += 1
                freed += size
                continue
            try:
                shutil.rmtree(job_dir, ignore_errors=True)
                deleted += 1
                freed += size
            except Exception as exc:
                logger.warning("retention: failed to delete %s: %s", job_dir, exc)
    if not dry_run and deleted:
        logger.info("retention: deleted %d output dirs, freed %d bytes", deleted, freed)
    return {"deleted": deleted, "freed_bytes": freed, "skipped": skipped}


def sweep_inputs(*, dry_run: bool = False) -> dict:
    """Delete input uploads older than `input_retention_hours` (0 = disabled)."""
    if settings.input_retention_hours <= 0:
        return {"deleted": 0, "freed_bytes": 0, "skipped": 0, "disabled": True}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.input_retention_hours)
    deleted = 0
    freed = 0
    if not UPLOAD_DIR.exists():
        return {"deleted": 0, "freed_bytes": 0, "skipped": 0}
    for user_dir in UPLOAD_DIR.iterdir():
        if not user_dir.is_dir():
            continue
        for entry in user_dir.iterdir():
            # Skip files (those are uploads in progress) — only delete
            # per-job dirs that have a stable mtime.
            if not entry.is_dir():
                continue
            try:
                mtime = datetime.fromtimestamp(entry.stat().st_mtime, tz=timezone.utc)
            except Exception:
                continue
            if mtime >= cutoff:
                continue
            size = 0
            try:
                for p in entry.rglob("*"):
                    if p.is_file():
                        size += p.stat().st_size
            except Exception:
                pass
            if dry_run:
                deleted += 1
                freed += size
                continue
            try:
                shutil.rmtree(entry, ignore_errors=True)
                deleted += 1
                freed += size
            except Exception as exc:
                logger.warning("retention: failed to delete input %s: %s", entry, exc)
    if not dry_run and deleted:
        logger.info("retention: deleted %d input dirs, freed %d bytes", deleted, freed)
    return {"deleted": deleted, "freed_bytes": freed, "skipped": 0}


def run_all(*, dry_run: bool = False) -> dict:
    """Run both output + input sweeps. Returns combined summary."""
    return {
        "outputs": sweep_outputs(dry_run=dry_run),
        "inputs": sweep_inputs(dry_run=dry_run),
        "ran_at": _now_iso(),
    }


__all__ = [
    "sweep_outputs",
    "sweep_inputs",
    "run_all",
]