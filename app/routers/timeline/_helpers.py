"""Timeline Studio — helpers (schema init, row mapping, path utilities).

Public API:
- MAX_CLIPS_PER_JOB
- ensure_schema()
- row_to_job(row), row_to_clip(row)
- timeline_root(), clip_dir(), timeline_output_dir(), make_job_id()
- get_video_duration(path)
"""
from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from typing import Any

from ...config import UPLOAD_DIR
from ...db import DB_BACKEND, _split_statements, _utc_now, get_connection, jload
from ...models.timeline import TimelineClipOut, TimelineJobOut

# Constants
MAX_CLIPS_PER_JOB = 5
TIMELINE_DIR_NAME = "timeline"
TIMELINE_UPLOAD_SUBDIR = "uploads"
TIMELINE_OUTPUT_SUBDIR = "outputs"


# ----- paths -----

def timeline_root(user_id: int) -> Path:
    return UPLOAD_DIR / str(user_id) / TIMELINE_DIR_NAME


def clip_dir(user_id: int, job_id: str, clip_idx: int) -> Path:
    return timeline_root(user_id) / job_id / f"clip_{clip_idx:02d}"


def timeline_output_dir(user_id: int, job_id: str) -> Path:
    p = timeline_root(user_id) / job_id / TIMELINE_OUTPUT_SUBDIR
    p.mkdir(parents=True, exist_ok=True)
    return p


def make_job_id() -> str:
    return uuid.uuid4().hex[:24]


# ----- schema -----

def ensure_schema() -> None:
    """Idempotent: create timeline_jobs + timeline_clips tables if missing."""
    with get_connection() as conn:
        if DB_BACKEND == "mysql":
            sql = """
            CREATE TABLE IF NOT EXISTS timeline_jobs (
                id              VARCHAR(64) PRIMARY KEY,
                user_id         INT NOT NULL,
                status          VARCHAR(32) NOT NULL,
                total_clips     INT NOT NULL DEFAULT 0,
                processed_clips INT NOT NULL DEFAULT 0,
                settings_json   TEXT NOT NULL,
                error           TEXT NOT NULL,
                created_at      VARCHAR(64) NOT NULL,
                updated_at      VARCHAR(64) NOT NULL,
                started_at      VARCHAR(64) NOT NULL,
                finished_at     VARCHAR(64) NOT NULL,
                INDEX idx_timeline_jobs_user (user_id, created_at)
            );
            CREATE TABLE IF NOT EXISTS timeline_clips (
                id           VARCHAR(64) PRIMARY KEY,
                job_id       VARCHAR(64) NOT NULL,
                user_id      INT NOT NULL,
                clip_index   INT NOT NULL,
                filename     TEXT NOT NULL,
                file_path    TEXT NOT NULL,
                file_size    BIGINT NOT NULL DEFAULT 0,
                duration_sec DOUBLE NOT NULL DEFAULT 0,
                status       VARCHAR(32) NOT NULL,
                srt_path     TEXT NOT NULL,
                ass_path     TEXT NOT NULL,
                output_path  TEXT NOT NULL,
                cues_json    TEXT NOT NULL,
                error        TEXT NOT NULL,
                created_at   VARCHAR(64) NOT NULL,
                updated_at   VARCHAR(64) NOT NULL,
                INDEX idx_timeline_clips_job (job_id, clip_index)
            );
            """
        else:
            sql = """
            CREATE TABLE IF NOT EXISTS timeline_jobs (
                id              TEXT PRIMARY KEY,
                user_id         INTEGER NOT NULL,
                status          TEXT NOT NULL,
                total_clips     INTEGER NOT NULL DEFAULT 0,
                processed_clips INTEGER NOT NULL DEFAULT 0,
                settings_json   TEXT NOT NULL DEFAULT '{}',
                error           TEXT NOT NULL DEFAULT '',
                created_at      TEXT NOT NULL,
                updated_at      TEXT NOT NULL DEFAULT '',
                started_at      TEXT NOT NULL DEFAULT '',
                finished_at     TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS timeline_clips (
                id           TEXT PRIMARY KEY,
                job_id       TEXT NOT NULL,
                user_id      INTEGER NOT NULL,
                clip_index   INTEGER NOT NULL,
                filename     TEXT NOT NULL DEFAULT '',
                file_path    TEXT NOT NULL DEFAULT '',
                file_size    INTEGER NOT NULL DEFAULT 0,
                duration_sec REAL NOT NULL DEFAULT 0,
                status       TEXT NOT NULL,
                srt_path     TEXT NOT NULL DEFAULT '',
                ass_path     TEXT NOT NULL DEFAULT '',
                output_path  TEXT NOT NULL DEFAULT '',
                cues_json    TEXT NOT NULL DEFAULT '[]',
                error        TEXT NOT NULL DEFAULT '',
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_timeline_jobs_user ON timeline_jobs(user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_timeline_clips_job ON timeline_clips(job_id, clip_index);
            """
        if hasattr(conn, "executescript"):
            conn.executescript(sql)
        else:
            for stmt in _split_statements(sql):
                if stmt.strip():
                    conn.execute(stmt)


# ----- row mappers -----

def row_to_job(row: Any) -> TimelineJobOut:
    clips: list[TimelineClipOut] = []
    with get_connection() as conn:
        clip_rows = conn.execute(
            "SELECT * FROM timeline_clips WHERE job_id = %s ORDER BY clip_index",
            (row["id"],)
        ).fetchall()
    for cr in clip_rows:
        clips.append(row_to_clip(cr))
    return TimelineJobOut(
        id=str(row["id"]),
        user_id=int(row["user_id"]),
        status=str(row["status"] or "created"),
        total_clips=int(row["total_clips"] or 0),
        processed_clips=int(row["processed_clips"] or 0),
        settings=jload(row["settings_json"], {}) if "settings_json" in row.keys() else {},
        error=str(row["error"] or ""),
        created_at=str(row["created_at"] or ""),
        updated_at=str(row["updated_at"] or ""),
        started_at=str(row["started_at"] or ""),
        finished_at=str(row["finished_at"] or ""),
        clips=clips,
    )


def row_to_clip(row: Any) -> TimelineClipOut:
    return TimelineClipOut(
        id=str(row["id"]),
        job_id=str(row["job_id"]),
        clip_index=int(row["clip_index"] or 0),
        filename=str(row["filename"] or ""),
        file_size=int(row["file_size"] or 0),
        duration_sec=float(row["duration_sec"] or 0),
        status=str(row["status"] or "pending"),
        srt_path=str(row["srt_path"] or ""),
        ass_path=str(row["ass_path"] or ""),
        output_path=str(row["output_path"] or ""),
        cues=jload(row["cues_json"], []) if "cues_json" in row.keys() else [],
        error=str(row["error"] or ""),
    )


# ----- ffprobe helper -----

def get_video_duration(path: Path) -> float:
    """Use ffprobe to get video duration in seconds."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=30
        )
        return float(result.stdout.strip() or 0.0)
    except Exception:
        return 0.0


# ----- ownership / lookup helpers -----

def verify_job_ownership(job_id: str, user_id: int, *, statuses: tuple[str, ...] | None = None) -> dict:
    """Verify the user owns the job. Optionally enforce allowed statuses.

    Returns the job row dict. Raises HTTPException(404/400) otherwise.
    """
    from fastapi import HTTPException  # local import to keep helpers dep-light
    row = get_connection().execute(
        "SELECT * FROM timeline_jobs WHERE id = %s AND user_id = %s", (job_id, user_id)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Job not found")
    if statuses and row["status"] not in statuses:
        raise HTTPException(400, f"Cannot perform in status: {row['status']}")
    return dict(row)
