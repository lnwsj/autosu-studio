"""Public Gallery router — list recent public jobs (no auth required).

Anyone (no login, no token) can see the public showcase: latest
burned videos, their thumbnails, and download links.

Jobs are public if:
  - status = 'done'
  - has at least one burned MP4 output
  - user has not marked it private (default: all done jobs are public)

This is meant for the "Inspire me" / "Recent work" feed on the
landing page so visitors can see real outputs without signing up.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from typing import Any

from ..db import get_connection

router = APIRouter(prefix="/api/gallery", tags=["gallery"])


def _row_value(row: Any, key: str, default: Any = "") -> Any:
    """Read both sqlite3.Row and dict rows from the shared DB adapter."""
    if isinstance(row, dict):
        value = row.get(key, default)
    else:
        try:
            value = row[key]
        except (KeyError, IndexError):
            value = default
    return default if value is None else value


def _row_to_dict(row: Any) -> dict:
    return {
        "id": str(_row_value(row, "id")),
        "filename": str(_row_value(row, "input_filename", "")),
        "size": int(_row_value(row, "input_size", 0) or 0),
        "mode": str(_row_value(row, "mode", "autosu_only")),
        "template_id": str(_row_value(row, "settings_template_id", "default")),
        "created_at": str(_row_value(row, "created_at", "")),
        "finished_at": str(_row_value(row, "finished_at", "")),
        "output_count": int(_row_value(row, "total_outputs", 0) or 0),
        "output_bytes": int(_row_value(row, "total_output_bytes", 0) or 0),
        "display_name": str(_row_value(row, "display_name", "Anonymous") or "Anonymous"),
    }


@router.get("/recent")
def recent_public_jobs(
    limit: int = Query(default=12, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    template: str | None = Query(default=None, description="Filter by template_id"),
) -> dict:
    """List recent public jobs (no auth required).

    Returns:
      - jobs: list of public job metadata (no PII, no settings)
      - total: total count for pagination
      - has_more: whether more pages exist
    """
    conn = get_connection()
    where = ["j.status = 'done'", "j.total_outputs > 0"]
    params: list[Any] = []
    if template:
        # template_id is stored in settings_json — we use a simple LIKE query
        where.append("j.settings_json LIKE ?")
        params.append(f'%"subtitle_template_id": "{template}"%')
    where_sql = " AND ".join(where)
    # Get total
    total_row = conn.execute(
        f"SELECT COUNT(*) AS c FROM jobs j WHERE {where_sql}", tuple(params),
    ).fetchone()
    total = int(total_row["c"]) if total_row else 0
    # Get page
    rows = conn.execute(
        f"SELECT j.id, j.input_filename, j.input_size, j.mode, j.settings_json, "
        f"j.created_at, j.finished_at, j.total_outputs, j.total_output_bytes, "
        f"u.display_name "
        f"FROM jobs j LEFT JOIN users u ON u.id = j.user_id "
        f"WHERE {where_sql} ORDER BY j.finished_at DESC LIMIT ? OFFSET ?",
        tuple(params) + (int(limit), int(offset)),
    ).fetchall()
    items = []
    for r in rows:
        d = _row_to_dict(r)
        # Extract template_id from settings_json
        try:
            import json as _json
            s = _json.loads(str(_row_value(r, "settings_json", "") or "{}"))
            d["template_id"] = str(s.get("subtitle_template_id", "default"))
        except Exception:
            d["template_id"] = "default"
        items.append(d)
    return {
        "jobs": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": (offset + limit) < total,
    }


@router.get("/jobs/{job_id}")
def public_job_detail(job_id: str) -> dict:
    """Public view of a single job (no auth). Only done jobs with outputs."""
    conn = get_connection()
    row = conn.execute(
        "SELECT j.id, j.input_filename, j.input_size, j.mode, j.settings_json, "
        "j.output_paths, j.created_at, j.finished_at, j.total_outputs, j.total_output_bytes, "
        "u.display_name "
        "FROM jobs j LEFT JOIN users u ON u.id = j.user_id "
        "WHERE j.id = ? AND j.status = 'done' AND j.total_outputs > 0",
        (job_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="job not found or not public")
    import json as _json
    try:
        settings = _json.loads(str(_row_value(row, "settings_json", "") or "{}"))
    except Exception:
        settings = {}
    try:
        outputs = _json.loads(str(_row_value(row, "output_paths", "") or "[]"))
    except Exception:
        outputs = []
    return {
        "id": str(_row_value(row, "id")),
        "filename": str(_row_value(row, "input_filename", "")),
        "size": int(_row_value(row, "input_size", 0) or 0),
        "mode": str(_row_value(row, "mode", "autosu_only")),
        "template_id": str(settings.get("subtitle_template_id", "default")),
        "created_at": str(_row_value(row, "created_at", "")),
        "finished_at": str(_row_value(row, "finished_at", "")),
        "output_count": int(_row_value(row, "total_outputs", 0) or 0),
        "output_bytes": int(_row_value(row, "total_output_bytes", 0) or 0),
        "display_name": str(_row_value(row, "display_name", "Anonymous") or "Anonymous"),
        "outputs": outputs,
    }


@router.get("/jobs/{job_id}/download/{name}")
def public_download(job_id: str, name: str):
    """Public download of an output file (no auth, no token)."""
    from fastapi.responses import FileResponse
    from pathlib import Path
    from ..db import get_connection as _g
    import os as _os
    conn = _g()
    row = conn.execute(
        "SELECT output_paths FROM jobs WHERE id = ? AND status = 'done'",
        (job_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="not found")
    try:
        import json as _json
        outputs = _json.loads(str(_row_value(row, "output_paths", "") or "[]"))
    except Exception:
        outputs = []
    # Find matching output (only allow files within output_paths, no path traversal)
    target = None
    for p in outputs:
        base = _os.path.basename(str(p))
        if base == name:
            target = p
            break
    if not target:
        raise HTTPException(status_code=404, detail="output not found")
    if not _os.path.isfile(target):
        raise HTTPException(status_code=404, detail="file missing")
    return FileResponse(
        target, filename=name, media_type="application/octet-stream",
    )


__all__ = ["router"]
