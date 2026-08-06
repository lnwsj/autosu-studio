"""
Job service — CRUD for jobs (only mode=autosu_only).
"""
from __future__ import annotations

import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import APP_DIR, OUTPUT_DIR, UPLOAD_DIR, settings
from ..db import _utc_now, get_connection, jload, jdump, row_to_dict, transaction
from ..models.job import JobOut, JobStatus


def redact_runtime_paths(value: Any) -> str:
    """Remove internal absolute roots from user-visible job state and logs."""
    text = str(value or "")
    roots = (
        (UPLOAD_DIR, "<upload>"),
        (OUTPUT_DIR, "<output>"),
        (settings.db_path.parent, "<data>"),
        (settings.whisper_models_dir, "<model>"),
        (settings.pathumma_models_dir, "<model>"),
        (Path.home(), "<home>"),
        (Path(sys.prefix), "<runtime>"),
        (APP_DIR, "<app>"),
    )
    for root, label in roots:
        try:
            raw = str(Path(root).expanduser().resolve())
        except Exception:
            raw = str(root)
        for variant in {raw, raw.replace("\\", "/")}:
            if variant:
                text = re.sub(re.escape(variant), label, text, flags=re.IGNORECASE)
    # Last-resort protection for dependency errors that mention executable,
    # font, cache, or temporary paths outside the configured application roots.
    text = re.sub(
        r"(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/])[^\s\"'<>]+",
        "<path>",
        text,
    )
    text = re.sub(
        r"(?<![A-Za-z0-9])/(?:home|opt|root|srv|tmp|etc|var|usr)(?:/[^\s\"'<>]+)*",
        "<path>",
        text,
    )
    return text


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
        status=str(_g("status", "pending")),  # type: ignore[arg-type]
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
) -> JobOut:
    """Create a new autosu_only job (status=pending, will be picked up by worker)."""
    job_id = str(uuid.uuid4())
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO jobs (id, user_id, mode, status, input_path, input_filename, "
            "input_size, settings_json, created_at) "
            "VALUES (?, ?, 'autosu_only', 'pending', ?, ?, ?, ?, ?)",
            (job_id, user_id, input_path, input_filename, input_size, jdump(settings), now),
        )
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'info', ?)",
            (job_id, now, f"Job created: {input_filename} ({input_size} bytes)"),
        )
    job = get_job(job_id, user_id=user_id)
    if not job:
        raise RuntimeError(f"job {job_id} disappeared after insert")
    # Fire webhook (fire-and-forget) — Sprint 5
    try:
        from . import webhook_service
        webhook_service.trigger("job.created", _job_out_to_dict(job))
    except Exception:
        pass
    return job


def _job_out_to_dict(job: JobOut | dict | None) -> dict:
    """Best-effort conversion of a JobOut (or row dict) to a plain dict for webhook payloads."""
    if job is None:
        return {}
    if isinstance(job, dict):
        return dict(job)
    return job.model_dump() if hasattr(job, "model_dump") else dict(job)


def public_job(job: JobOut) -> JobOut:
    """Return a browser-safe copy without absolute filesystem paths."""
    public_settings = dict(job.settings or {})
    if "font_path" in public_settings:
        public_settings["font_path"] = ""
    return job.model_copy(
        update={
            "input_path": "",
            "output_paths": [Path(value).name for value in (job.output_paths or [])],
            "settings": public_settings,
            "progress_msg": redact_runtime_paths(job.progress_msg),
            "error": redact_runtime_paths(job.error),
        }
    )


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
    """List jobs for a user, newest first, with rich filters for the History page.

    Filters (all optional):
      - status_filter: pending/running/done/error/cancelled or "*" for all
      - mode_filter: autosu_only (others TBD)
      - date_from/date_to: ISO prefix match on created_at (e.g. "2026-08-03")
      - search: LIKE %filename%

    Sort: sort_by in {created_at, finished_at, total_output_bytes, input_filename, status};
    sort_dir in {ASC, DESC}.
    """
    conn = get_connection()
    where = ["user_id = ?"]
    args: list[Any] = [user_id]
    if status_filter and status_filter not in ("*", "", "all"):
        # Allow comma-separated (e.g. "done,error") → IN (?,?,...)
        statuses = [s.strip() for s in status_filter.split(",") if s.strip()]
        if len(statuses) == 1:
            where.append("status = ?")
            args.append(statuses[0])
        elif len(statuses) > 1:
            placeholders = ",".join(["?"] * len(statuses))
            where.append(f"status IN ({placeholders})")
            args.extend(statuses)
    if mode_filter and mode_filter not in ("*", "", "all"):
        # Allow comma-separated
        modes = [m.strip() for m in mode_filter.split(",") if m.strip()]
        if len(modes) == 1:
            where.append("mode = ?")
            args.append(modes[0])
        elif len(modes) > 1:
            placeholders = ",".join(["?"] * len(modes))
            where.append(f"mode IN ({placeholders})")
            args.extend(modes)
    if date_from:
        where.append("created_at >= ?")
        args.append(date_from)
    if date_to:
        # date_to is inclusive — bump to next day for "less than"
        where.append("created_at < ?")
        # If only YYYY-MM-DD given, bump one day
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
    # Whitelist sort columns to prevent SQL injection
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


def get_cues(job_id: str, *, user_id: int | None = None) -> list[dict] | None:
    """Read cues from the SRT sidecar in the job's output dir.

    Returns: [{"index": 1, "start": 0.0, "end": 0.5, "text": "hello"}, ...]
    Or None if no SRT file exists.
    """
    job = get_job(job_id, user_id=user_id)
    if not job:
        return None
    # Find SRT file in output paths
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
    import re
    cues: list[dict] = []
    blocks = re.split(r"\r?\n\r?\n", content.strip())
    for blk in blocks:
        lines = blk.strip().split("\n")
        if len(lines) < 2:
            continue
        # First line: index (skip if not numeric)
        try:
            idx = int(lines[0].strip())
        except ValueError:
            # No index line — use position +1
            idx = len(cues) + 1
            timing_line = lines[0]
            text_lines = lines[1:]
        else:
            timing_line = lines[1] if len(lines) > 1 else ""
            text_lines = lines[2:]
        # Parse timing "00:00:00,000 --> 00:00:01,000"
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


def get_events(job_id: str, *, limit: int = 200) -> list[dict]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, ts, level, message FROM job_events WHERE job_id = ? "
        "ORDER BY id ASC LIMIT ?",
        (job_id, limit),
    ).fetchall()
    events = [dict(r) for r in rows]
    for event in events:
        event["message"] = redact_runtime_paths(event.get("message", ""))
    return events


# ---------------------------------------------------------------------------
# Update (worker-side)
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
        job_id = str(row["id"])
        cur = conn.execute(
            "UPDATE jobs SET status = 'running', started_at = ?, "
            "progress_pct = 0, progress_msg = 'Picked up by worker' "
            "WHERE id = ? AND status = 'pending'",
            (now, job_id),
        )
        if cur.rowcount == 0:
            return None
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'info', ?)",
            (job_id, now, "Job claimed by worker"),
        )
    claimed = get_job_any(job_id)
    # Fire webhook (fire-and-forget) — Sprint 5
    try:
        from . import webhook_service
        webhook_service.trigger("job.started", claimed or {"id": job_id})
    except Exception:
        pass
    return claimed


def update_progress(job_id: str, *, pct: int, msg: str) -> None:
    pct = max(0, min(100, int(pct)))
    msg = redact_runtime_paths(msg)[:4000]
    with transaction() as conn:
        conn.execute(
            "UPDATE jobs SET progress_pct = ?, progress_msg = ?, updated_at = ? WHERE id = ?",
            (pct, msg, _utc_now(), job_id),
        )
    # Publish to realtime subscribers (thread-safe fire-and-forget)
    try:
        from ..realtime import publish_threadsafe
        publish_threadsafe(job_id, {
            "type": "progress",
            "pct": pct,
            "msg": msg,
        })
    except Exception:
        pass


def append_event(job_id: str, message: str, level: str = "info") -> None:
    safe_message = redact_runtime_paths(message)[:8000]
    with transaction() as conn:
        cur = conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, ?, ?)",
            (job_id, _utc_now(), level, safe_message),
        )
        ev_id = int(cur.lastrowid)
    # Publish to realtime subscribers
    try:
        from ..realtime import publish_threadsafe
        publish_threadsafe(job_id, {
            "type": "event",
            "event_id": ev_id,
            "level": level,
            "message": safe_message,
        })
    except Exception:
        pass


def complete_job(
    job_id: str,
    *,
    output_paths: list[str],
    output_zip_path: str = "",
    total_output_bytes: int = 0,
    total_outputs: int | None = None,
) -> None:
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'done', progress_pct = 100, "
            "progress_msg = 'Completed', output_paths = ?, output_zip_path = ?, "
            "total_outputs = ?, total_output_bytes = ?, finished_at = ? "
            "WHERE id = ?",
            (
                jdump(output_paths),
                output_zip_path,
                total_outputs if total_outputs is not None else len(output_paths),
                int(total_output_bytes),
                now,
                job_id,
            ),
        )
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'info', ?)",
            (job_id, now, f"Job done: {len(output_paths)} output(s)"),
        )
    try:
        from ..realtime import publish_threadsafe
        publish_threadsafe(job_id, {
            "type": "done",
            "status": "done",
            "outputs": [Path(str(p)).name for p in output_paths],
            "total_bytes": int(total_output_bytes),
        })
    except Exception:
        pass
    # Fire webhook (fire-and-forget) — Sprint 5
    try:
        from . import webhook_service
        snapshot = get_job_any(job_id) or {"id": job_id, "user_id": 0, "status": "done"}
        webhook_service.trigger("job.done", snapshot)
    except Exception:
        pass


def fail_job(job_id: str, *, error: str) -> None:
    now = _utc_now()
    msg = redact_runtime_paths(error)[:1000]
    with transaction() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'error', error = ?, finished_at = ? WHERE id = ?",
            (msg, now, job_id),
        )
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'error', ?)",
            (job_id, now, f"Job failed: {msg}"[:1000]),
        )
    try:
        from ..realtime import publish_threadsafe
        publish_threadsafe(job_id, {"type": "error", "status": "error", "message": msg})
    except Exception:
        pass
    # Fire webhook (fire-and-forget) — Sprint 5
    try:
        from . import webhook_service
        snapshot = get_job_any(job_id) or {"id": job_id, "user_id": 0, "status": "error"}
        webhook_service.trigger("job.error", snapshot)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Cancel / Delete
# ---------------------------------------------------------------------------
def cancel_job(job_id: str, *, user_id: int) -> bool:
    """Mark a pending/running job as cancelled. Returns True if it changed."""
    now = _utc_now()
    with transaction() as conn:
        cur = conn.execute(
            "UPDATE jobs SET status = 'cancelled', finished_at = ?, "
            "error = 'Cancelled by user' "
            "WHERE id = ? AND user_id = ? AND status IN ('pending', 'running')",
            (now, job_id, user_id),
        )
        if cur.rowcount == 0:
            return False
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'warn', ?)",
            (job_id, now, "Job cancelled by user"),
        )
    try:
        from ..realtime import publish_threadsafe
        publish_threadsafe(job_id, {"type": "cancelled", "status": "cancelled"})
    except Exception:
        pass
    # Fire webhook (fire-and-forget) — Sprint 5
    try:
        from . import webhook_service
        snapshot = get_job_any(job_id) or {"id": job_id, "user_id": int(user_id), "status": "cancelled"}
        webhook_service.trigger("job.cancelled", snapshot)
    except Exception:
        pass
    return True


def delete_job(job_id: str, *, user_id: int) -> tuple[bool, bool]:
    """Delete a job and its files. Returns (deleted, cancelled)."""
    job = get_job(job_id, user_id=user_id)
    if not job:
        return (False, False)
    if job.status in ("pending", "running"):
        # Cancellation and deletion are intentionally separate operations.  A
        # worker must be able to observe the cancelled row before any cleanup.
        return (False, False)
    # delete files
    for p in job.output_paths:
        try:
            Path(p).unlink(missing_ok=True)
        except Exception:
            pass
    if job.output_paths:
        # remove the job's output dir
        if job.output_paths:
            out_dir = Path(job.output_paths[0]).parent
            try:
                out_dir.rmdir()  # only if empty
            except Exception:
                pass
    with transaction() as conn:
        conn.execute("DELETE FROM jobs WHERE id = ? AND user_id = ?", (job_id, user_id))
    return (True, False)


def bulk_delete_jobs(job_ids: list[str], *, user_id: int) -> tuple[int, int]:
    """Delete many jobs in one shot. Returns (deleted_count, cancelled_count)."""
    deleted = 0
    cancelled = 0
    for jid in job_ids:
        try:
            d, c = delete_job(jid, user_id=user_id)
            if d:
                deleted += 1
            if c:
                cancelled += 1
        except Exception:
            pass
    return (deleted, cancelled)


def rerun_job(job_id: str, *, user_id: int) -> "JobOut | None":
    """Clone an existing job (same input + settings) and queue a new one.

    Returns the new JobOut, or None if the original job not found / input file gone.
    """
    orig = get_job(job_id, user_id=user_id)
    if not orig:
        return None
    input_path = orig.input_path
    if not input_path or not Path(input_path).exists():
        return None
    return create_autosu_job(
        user_id=user_id,
        input_path=input_path,
        input_filename=orig.input_filename,
        input_size=int(orig.input_size or 0),
        settings=jload(orig.settings, default={}) or {},
    )


def cleanup_retention() -> dict[str, int]:
    """Remove expired input/output media while preserving job metadata."""
    now = datetime.now(timezone.utc)
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, input_path, output_paths, finished_at FROM jobs "
        "WHERE status IN ('done', 'error', 'cancelled') AND finished_at <> ''"
    ).fetchall()
    inputs_removed = 0
    outputs_removed = 0

    def expired(finished_at: str, seconds: int) -> bool:
        if seconds <= 0:
            return False
        try:
            value = datetime.fromisoformat(str(finished_at).replace("Z", "+00:00"))
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return (now - value).total_seconds() >= seconds
        except (TypeError, ValueError):
            return False

    def safe_unlink(raw: str, root: Path) -> bool:
        if not raw:
            return False
        try:
            target = Path(raw).resolve(strict=True)
            target.relative_to(root.resolve(strict=True))
            target.unlink()
            return True
        except (FileNotFoundError, OSError, ValueError):
            return False

    for raw_row in rows:
        row = dict(raw_row)
        job_id = str(row["id"])
        updates: dict[str, Any] = {}
        if expired(str(row.get("finished_at", "")), settings.output_retention_minutes * 60):
            paths = jload(row.get("output_paths", "[]"), default=[]) or []
            for raw_path in paths:
                if safe_unlink(str(raw_path), OUTPUT_DIR):
                    outputs_removed += 1
            if paths:
                updates.update({"output_paths": "[]", "total_outputs": 0, "total_output_bytes": 0})
        if expired(str(row.get("finished_at", "")), settings.input_retention_hours * 3600):
            input_path = str(row.get("input_path", ""))
            if safe_unlink(input_path, UPLOAD_DIR):
                inputs_removed += 1
            if input_path:
                updates["input_path"] = ""
        if updates:
            assignments = ", ".join(f"{name} = ?" for name in updates)
            with transaction() as tx:
                tx.execute(
                    f"UPDATE jobs SET {assignments}, expired_at = ? WHERE id = ?",
                    tuple(updates.values()) + (_utc_now(), job_id),
                )
    return {"inputs_removed": inputs_removed, "outputs_removed": outputs_removed}


# ---------------------------------------------------------------------------
# Stats (admin)
# ---------------------------------------------------------------------------
def count_jobs() -> int:
    conn = get_connection()
    row = conn.execute("SELECT COUNT(*) AS c FROM jobs").fetchone()
    return int(row["c"]) if row else 0


def count_by_status() -> dict[str, int]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT status, COUNT(*) AS c FROM jobs GROUP BY status"
    ).fetchall()
    return {str(r["status"]): int(r["c"]) for r in rows}


def user_dashboard_stats(user_id: int) -> dict[str, Any]:
    """Per-user dashboard metrics.

    Returns:
      - total_jobs, total_done, total_error, total_pending
      - total_output_bytes (sum of done jobs)
      - total_outputs (count of output files)
      - today_jobs, week_jobs, month_jobs (new jobs created in period)
      - most_used_template (top template_id in done jobs)
      - most_recent_job (summary dict)
    """
    conn = get_connection()
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS c FROM jobs WHERE user_id = ? GROUP BY status",
        (user_id,),
    ).fetchall()
    status = {str(r["status"]): int(r["c"]) for r in by_status}
    total = sum(status.values())
    done = status.get("done", 0)
    err = status.get("error", 0)
    pend = status.get("pending", 0) + status.get("running", 0)

    # Output bytes (from done jobs' settings_json output_paths not easy to compute
    # without fetching each; we just use total_output_bytes column sum)
    byte_row = conn.execute(
        "SELECT COALESCE(SUM(total_output_bytes), 0) AS b, COALESCE(SUM(total_outputs), 0) AS n "
        "FROM jobs WHERE user_id = ? AND status = 'done'",
        (user_id,),
    ).fetchone()
    total_bytes = int(byte_row["b"] or 0) if byte_row else 0
    total_outputs = int(byte_row["n"] or 0) if byte_row else 0

    # Time-window counts (use Python-computed dates for backend-agnostic)
    from datetime import datetime, timezone, timedelta
    now_utc = datetime.now(timezone.utc)
    today_iso = now_utc.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    week_iso = (now_utc - timedelta(days=7)).isoformat()
    month_iso = (now_utc - timedelta(days=30)).isoformat()
    today = conn.execute(
        "SELECT COUNT(*) AS c FROM jobs WHERE user_id = ? AND created_at >= ?",
        (user_id, today_iso),
    ).fetchone()
    week = conn.execute(
        "SELECT COUNT(*) AS c FROM jobs WHERE user_id = ? AND created_at >= ?",
        (user_id, week_iso),
    ).fetchone()
    month = conn.execute(
        "SELECT COUNT(*) AS c FROM jobs WHERE user_id = ? AND created_at >= ?",
        (user_id, month_iso),
    ).fetchone()

    # Most-used template (parse settings_json)
    tpl_rows = conn.execute(
        "SELECT settings_json FROM jobs WHERE user_id = ? AND status = 'done'",
        (user_id,),
    ).fetchall()
    from collections import Counter
    tpl_counter: Counter = Counter()
    for r in tpl_rows:
        try:
            s = json.loads(str(r["settings_json"] or "{}"))
            tid = s.get("subtitle_template_id") or "default"
            tpl_counter[tid] += 1
        except Exception:
            pass
    most_used = tpl_counter.most_common(1)[0][0] if tpl_counter else None

    # Most recent job
    recent_row = conn.execute(
        "SELECT id, input_filename, status, created_at FROM jobs WHERE user_id = ? "
        "ORDER BY created_at DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    most_recent = dict(recent_row) if recent_row else None

    return {
        "total_jobs": total,
        "total_done": done,
        "total_error": err,
        "total_pending": pend,
        "total_output_bytes": total_bytes,
        "total_outputs": total_outputs,
        "today_jobs": int(today["c"] or 0) if today else 0,
        "week_jobs": int(week["c"] or 0) if week else 0,
        "month_jobs": int(month["c"] or 0) if month else 0,
        "most_used_template": most_used,
        "most_recent_job": most_recent,
    }


def admin_dashboard_stats() -> dict[str, Any]:
    """Admin-only: global stats (all users).

    Returns:
      - total_users, total_jobs
      - status breakdown
      - total_output_bytes
      - top users by job count
      - jobs by mode
    """
    conn = get_connection()
    # Users count
    u_row = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()
    total_users = int(u_row["c"]) if u_row else 0
    # Jobs by status
    by_status_rows = conn.execute(
        "SELECT status, COUNT(*) AS c FROM jobs GROUP BY status"
    ).fetchall()
    by_status = {str(r["status"]): int(r["c"]) for r in by_status_rows}
    # Jobs by mode
    by_mode_rows = conn.execute(
        "SELECT mode, COUNT(*) AS c FROM jobs GROUP BY mode"
    ).fetchall()
    by_mode = {str(r["mode"]): int(r["c"]) for r in by_mode_rows}
    # Total output bytes
    byte_row = conn.execute(
        "SELECT COALESCE(SUM(total_output_bytes), 0) AS b FROM jobs WHERE status = 'done'"
    ).fetchone()
    total_bytes = int(byte_row["b"] or 0) if byte_row else 0
    # Top users
    top_rows = conn.execute(
        "SELECT u.email, u.display_name, COUNT(j.id) AS cnt, "
        "       COALESCE(SUM(j.total_output_bytes), 0) AS bytes "
        "FROM users u LEFT JOIN jobs j ON j.user_id = u.id "
        "GROUP BY u.id ORDER BY cnt DESC LIMIT 5"
    ).fetchall()
    top_users = [
        {
            "email": str(r["email"]),
            "display_name": str(r.get("display_name", "") or ""),
            "job_count": int(r["cnt"] or 0),
            "output_bytes": int(r["bytes"] or 0),
        }
        for r in top_rows
    ]
    total_jobs = sum(by_status.values())
    return {
        "total_users": total_users,
        "total_jobs": total_jobs,
        "by_status": by_status,
        "by_mode": by_mode,
        "total_output_bytes": total_bytes,
        "top_users": top_users,
    }


__all__ = [
    "create_autosu_job",
    "list_jobs",
    "get_job",
    "get_job_any",
    "get_events",
    "claim_pending_job",
    "update_progress",
    "append_event",
    "complete_job",
    "fail_job",
    "cancel_job",
    "delete_job",
    "bulk_delete_jobs",
    "rerun_job",
    "cleanup_retention",
    "count_jobs",
    "count_by_status",
    "user_dashboard_stats",
    "admin_dashboard_stats",
    "public_job",
]
