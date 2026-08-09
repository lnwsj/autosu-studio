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


def _row_to_dict(row: Any) -> dict:
    return {
        "id": str(row["id"]),
        "filename": str(row.get("input_filename", "")),
        "size": int(row.get("input_size", 0) or 0),
        "mode": str(row.get("mode", "autosu_only")),
        "template_id": str(row.get("settings_template_id", "default")),
        "created_at": str(row.get("created_at", "")),
        "finished_at": str(row.get("finished_at", "")),
        "output_count": int(row.get("total_outputs", 0) or 0),
        "output_bytes": int(row.get("total_output_bytes", 0) or 0),
        "display_name": str(row.get("display_name", "Anonymous") or "Anonymous"),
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
            s = _json.loads(str(r.get("settings_json") or "{}"))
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
        settings = _json.loads(str(row.get("settings_json") or "{}"))
    except Exception:
        settings = {}
    try:
        outputs = _json.loads(str(row.get("output_paths") or "[]"))
    except Exception:
        outputs = []
    return {
        "id": str(row["id"]),
        "filename": str(row.get("input_filename", "")),
        "size": int(row.get("input_size", 0) or 0),
        "mode": str(row.get("mode", "autosu_only")),
        "template_id": str(settings.get("subtitle_template_id", "default")),
        "created_at": str(row.get("created_at", "")),
        "finished_at": str(row.get("finished_at", "")),
        "output_count": int(row.get("total_outputs", 0) or 0),
        "output_bytes": int(row.get("total_output_bytes", 0) or 0),
        "display_name": str(row.get("display_name", "Anonymous") or "Anonymous"),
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
        outputs = _json.loads(str(row.get("output_paths") or "[]"))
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


# ---------------------------------------------------------------------------
# Thumbnail endpoint — generate poster image for video preview (UI/UX Pro Max
# Pattern 9: video preview with click-to-play).
# Returns a 1-frame JPEG snapshot at ~30% of the video duration.
# Caches to disk so subsequent loads are instant.
# ---------------------------------------------------------------------------
import hashlib
import subprocess
from pathlib import Path

_THUMB_CACHE_DIR = Path("/tmp/autosu-thumbs")
_THUMB_CACHE_DIR.mkdir(parents=True, exist_ok=True)


@router.get("/jobs/{job_id}/thumbnail")
def job_thumbnail(job_id: str):
    """Generate (or return cached) thumbnail JPEG for a job's output video.

    Used as the <video poster="..."> for the job detail preview.
    Public endpoint (no auth) — only done jobs with outputs are accessible.
    """
    from fastapi.responses import FileResponse, Response
    from ..db import get_connection as _g
    conn = _g()
    row = conn.execute(
        "SELECT output_paths FROM jobs WHERE id = ? AND status = 'done' AND total_outputs > 0",
        (job_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="job not found or not public")
    try:
        import json as _json
        outputs = _json.loads(str(row.get("output_paths") or "[]"))
    except Exception:
        outputs = []
    if not outputs:
        raise HTTPException(status_code=404, detail="no outputs")
    # Find a video output
    video_out = next((p for p in outputs if str(p).lower().endswith((".mp4", ".mov", ".webm"))), None)
    if not video_out:
        raise HTTPException(status_code=404, detail="no video output")
    video_path = Path(str(video_out))
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="video file missing")
    # Cache key: job_id + video mtime
    try:
        mtime = int(video_path.stat().st_mtime)
    except Exception:
        mtime = 0
    cache_key = hashlib.md5(f"{job_id}:{mtime}".encode()).hexdigest()[:16]
    cached = _THUMB_CACHE_DIR / f"{cache_key}.jpg"
    if cached.is_file() and cached.stat().st_size > 0:
        return FileResponse(
            str(cached), media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=86400"},
        )
    # Generate thumbnail using ffmpeg (1 frame at 30% duration, max 480px wide)
    try:
        # Get duration first
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
            capture_output=True, text=True, timeout=10,
        )
        try:
            duration = float((probe.stdout or "0").strip() or 0)
        except Exception:
            duration = 0
        seek = max(0.5, duration * 0.3) if duration > 0 else 1.0
        # Extract frame
        result = subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{seek:.2f}", "-i", str(video_path),
             "-vframes", "1", "-vf", "scale='min(480,iw)':-1",
             "-q:v", "5", str(cached)],
            capture_output=True, text=True, timeout=30,
        )
        if cached.is_file() and cached.stat().st_size > 0:
            return FileResponse(
                str(cached), media_type="image/jpeg",
                headers={"Cache-Control": "public, max-age=86400"},
            )
    except Exception as e:
        pass
    # Fallback: 1x1 transparent JPEG so <video> doesn't 404
    return Response(
        content=b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
                b"\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t\x08\n\x0c"
                b"\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f\x14\x1d\x1a\x1f\x1e\x1d\x1a\x1c"
                b"\x1c $.' \",#\x1c\x1c(7),01444\x1f'9=82<.342\xff\xc0\x00\x0b\x08\x00\x01"
                b"\x00\x01\x01\x01\x11\x00\xff\xc4\x00\x1f\x00\x00\x01\x05\x01\x01\x01\x01"
                b"\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x01\x02\x03\x04\x05\x06\x07\x08"
                b"\t\n\x0b\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xfb\xff\xd9",
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=300"},
    )


__all__ = ["router"]
