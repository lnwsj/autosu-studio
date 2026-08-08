"""Job repository — DB CRUD: create, list, get, save_cues, get_srt_path, get_events.

Read + write operations on the ``jobs`` table. Lifecycle (claim/progress/complete)
lives in ``lifecycle.py``. Statistics live in ``queries.py``.
"""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from ...db import _utc_now, get_connection, jload, jdump, row_to_dict, transaction
from ...models.job import JobOut


# ---------------------------------------------------------------------------
# Row mapping
# ---------------------------------------------------------------------------
def _row_to_job(row: Any) -> JobOut:
    """Build a JobOut from a sqlite3.Row. Uses [] access for compatibility."""

    def _g(key: str, default: Any = "") -> Any:
        try:
            v = row[key]
        except (KeyError, IndexError):
            return default
        return v if v is not None else default

    def _gi(key: str, default: int = 0) -> int:
        try:
            v = row[key]
        except (KeyError, IndexError):
            return default
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return default

    return JobOut(
        id=str(_g("id", "")),
        user_id=_gi("user_id", 0),
        mode=str(_g("mode", "autosu_only")),
        status=str(_g("status", "pending")),
        input_path=str(_g("input_path", "")),
        input_filename=str(_g("input_filename", "")),
        input_size=_gi("input_size", 0),
        progress_pct=_gi("progress_pct", 0),
        progress_msg=str(_g("progress_msg", "")),
        error=str(_g("error", "")),
        output_paths=jload(_g("output_paths", "[]"), default=[]),
        total_outputs=_gi("total_outputs", 0),
        total_output_bytes=_gi("total_output_bytes", 0),
        settings=jload(_g("settings_json", "{}"), default={}),
        created_at=str(_g("created_at", "")),
        started_at=str(_g("started_at", "")),
        finished_at=str(_g("finished_at", "")),
        batch_id=str(_g("batch_id", "")),
    )


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------
def create_autosu_job(
    *,
    user_id: int,
    input_path: str,
    input_filename: str,
    input_size: int,
    settings: dict,
    batch_id: str = "",
    client_ip: str = "",
) -> JobOut:
    """Create a new autosu_only job (status=pending, will be picked up by worker)."""
    job_id = str(uuid.uuid4())
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO jobs (id, user_id, mode, status, input_path, input_filename, "
            "input_size, settings_json, batch_id, client_ip, created_at) "
            "VALUES (?, ?, 'autosu_only', 'pending', ?, ?, ?, ?, ?, ?, ?)",
            (job_id, user_id, input_path, input_filename, input_size, jdump(settings), batch_id, client_ip, now),
        )
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'info', ?)",
            (job_id, now, f"Job created: {input_filename} ({input_size} bytes)"),
        )
    job = get_job(job_id, user_id=user_id)
    if not job:
        raise RuntimeError(f"job {job_id} disappeared after insert")
    return job


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------
def list_jobs(
    *,
    user_id: int,
    limit: int = 50,
    offset: int = 0,
    status_filter: str | None = None,
    mode_filter: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    search: str | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "DESC",
) -> tuple[list[JobOut], int]:
    """List jobs for a user with rich filters. Returns (items, total_count)."""
    conn = get_connection()
    where = ["user_id = ?"]
    args: list[Any] = [user_id]
    if status_filter and status_filter not in ("*", "", "all"):
        statuses = [s.strip() for s in status_filter.split(",") if s.strip()]
        if len(statuses) == 1:
            where.append("status = ?")
            args.append(statuses[0])
        elif len(statuses) > 1:
            where.append(f"status IN ({','.join(['?'] * len(statuses))})")
            args.extend(statuses)
    if mode_filter and mode_filter not in ("*", "", "all"):
        modes = [m.strip() for m in mode_filter.split(",") if m.strip()]
        if len(modes) == 1:
            where.append("mode = ?")
            args.append(modes[0])
        elif len(modes) > 1:
            where.append(f"mode IN ({','.join(['?'] * len(modes))})")
            args.extend(modes)
    if date_from:
        where.append("created_at >= ?")
        args.append(date_from)
    if date_to:
        # date_to is inclusive — bump to next day for "less than"
        where.append("created_at < ?")
        if len(date_to) == 10:
            from datetime import datetime, timedelta
            try:
                d = datetime.strptime(date_to, "%Y-%m-%d") + timedelta(days=1)
                date_to = d.strftime("%Y-%m-%d")
            except ValueError:
                pass
        args.append(date_to)
    if search:
        where.append("(input_filename LIKE ? OR id LIKE ?)")
        like = f"%{search}%"
        args.append(like)
        args.append(like)
    where_sql = " AND ".join(where)
    if sort_by not in (
        "created_at", "finished_at", "total_output_bytes",
        "input_filename", "status", "input_size", "started_at",
    ):
        sort_by = "created_at"
    safe_dir = "ASC" if (sort_dir or "").upper() == "ASC" else "DESC"
    rows = conn.execute(
        f"SELECT * FROM jobs WHERE {where_sql} ORDER BY {sort_by} {safe_dir} LIMIT ? OFFSET ?",
        (*args, limit, offset),
    ).fetchall()
    total_row = conn.execute(
        f"SELECT COUNT(*) AS c FROM jobs WHERE {where_sql}", tuple(args)
    ).fetchone()
    total = int(total_row["c"]) if total_row else 0
    return [_row_to_job(r) for r in rows], total


def get_job(job_id: str, *, user_id: int | None = None) -> JobOut | None:
    conn = get_connection()
    if user_id is None:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM jobs WHERE id = ? AND user_id = ?", (job_id, user_id)
        ).fetchone()
    if not row:
        return None
    return _row_to_job(row)


def get_job_any(job_id: str) -> dict | None:
    """Worker-side helper: fetch a job regardless of owner."""
    conn = get_connection()
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return row_to_dict(row) if row else None


# ---------------------------------------------------------------------------
# SRT / cues
# ---------------------------------------------------------------------------
def get_cues(job_id: str, *, user_id: int | None = None) -> list[dict] | None:
    """Read cues from the SRT sidecar in the job's output dir."""
    job = get_job(job_id, user_id=user_id)
    if not job:
        return None
    srt_path = None
    for p in job.output_paths or []:
        if p.endswith(".srt"):
            srt_path = p
            break
    if not srt_path or not Path(srt_path).exists():
        return None
    return parse_srt(Path(srt_path).read_text(encoding="utf-8"))


def parse_srt(content: str) -> list[dict]:
    """Parse SRT-format text into list of cues.

    Each cue: {"index": int, "start": float (sec), "end": float (sec), "text": str}
    """
    cues: list[dict] = []
    blocks = re.split(r"\r?\n\r?\n", content.strip())
    for blk in blocks:
        lines = blk.strip().split("\n")
        if len(lines) < 2:
            continue
        try:
            idx = int(lines[0].strip())
            timing_line = lines[1] if len(lines) > 1 else ""
            text_lines = lines[2:]
        except ValueError:
            idx = len(cues) + 1
            timing_line = lines[0]
            text_lines = lines[1:]
        m = re.match(
            r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})",
            timing_line.strip(),
        )
        if not m:
            continue
        h, mn, s, ms, h2, mn2, s2, ms2 = (int(x) for x in m.groups())
        start = h * 3600 + mn * 60 + s + ms / 1000.0
        end = h2 * 3600 + mn2 * 60 + s2 + ms2 / 1000.0
        text = "\n".join(text_lines).strip()
        cues.append({"index": idx, "start": start, "end": end, "text": text})
    return cues


def format_srt(cues: list[dict]) -> str:
    """Format a list of cues as SRT text."""

    def fmt(sec: float) -> str:
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = int(sec % 60)
        ms = int(round((sec - int(sec)) * 1000))
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    out: list[str] = []
    for i, c in enumerate(cues, 1):
        out.append(str(i))
        out.append(f"{fmt(c['start'])} --> {fmt(c['end'])}")
        out.append(c.get("text", ""))
        out.append("")
    return "\n".join(out)


def save_cues(job_id: str, cues: list[dict], *, user_id: int) -> bool:
    """Overwrite the SRT sidecar with new cue text. Returns True on success."""
    job = get_job(job_id, user_id=user_id)
    if not job:
        return False
    srt_path = None
    for p in job.output_paths or []:
        if p.endswith(".srt"):
            srt_path = p
            break
    if not srt_path:
        return False
    Path(srt_path).write_text(format_srt(cues), encoding="utf-8")
    return True


def get_srt_path(job_id: str, *, user_id: int | None = None) -> str | None:
    """Return the absolute path to the job's SRT sidecar, or None."""
    job = get_job(job_id, user_id=user_id)
    if not job:
        return None
    for p in job.output_paths or []:
        if p.endswith(".srt"):
            return p
    return None


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------
def get_events(job_id: str, *, limit: int = 200) -> list[dict]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, ts, level, message FROM job_events WHERE job_id = ? "
        "ORDER BY id ASC LIMIT ?",
        (job_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]
