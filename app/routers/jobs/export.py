"""Jobs router — export & download endpoints.

Includes:
- export.csv (filtered job list as CSV)
- export.srt / export.vtt (subtitle file downloads)
- reburn (re-queue with new template)
- download/bulk (multi-job ZIP)
- download (single or multi-file ZIP)
- output/{name} (download a single output file)
"""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response, StreamingResponse

from ...db import jdump, jload, transaction
from ...deps import get_current_user
from ...services import job_service

router = APIRouter(prefix="/api/jobs")


# ---------------------------------------------------------------------------
# CSV export of the filtered list
# ---------------------------------------------------------------------------
@router.get("/export.csv")
def export_csv(
    user: Annotated[dict, Depends(get_current_user)],
    status: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> Response:
    """Stream the filtered job list as a CSV download (no pagination)."""
    import csv
    jobs, _ = job_service.list_jobs(
        user_id=int(user["id"]), limit=10000, offset=0,
        status_filter=status, mode_filter=mode, date_from=date_from,
        date_to=date_to, search=q,
    )
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "job_id", "mode", "status", "filename", "size_bytes",
        "created_at", "started_at", "finished_at", "error",
        "output_count", "output_bytes",
    ])
    for j in jobs:
        w.writerow([
            j.id, j.mode, j.status, j.input_filename, j.input_size,
            j.created_at, j.started_at, j.finished_at, j.error,
            j.total_outputs, j.total_output_bytes,
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="autosu-jobs.csv"'},
    )


# ---------------------------------------------------------------------------
# SRT / VTT exports
# ---------------------------------------------------------------------------
@router.get("/{job_id}/export.srt")
def export_srt(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> Response:
    """Download the SRT cues as a file."""
    path = job_service.get_srt_path(job_id, user_id=int(user["id"]))
    if not path or not Path(path).exists():
        raise HTTPException(404, detail="no SRT cues for this job")
    return FileResponse(
        path, media_type="application/x-subrip",
        filename=f"{job_id[:8]}.srt",
    )


@router.get("/{job_id}/export.vtt")
def export_vtt(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> Response:
    """Download the SRT cues converted to WebVTT."""
    cues = job_service.get_cues(job_id, user_id=int(user["id"]))
    if cues is None:
        raise HTTPException(404, detail="no SRT cues for this job")

    def fmt(sec: float) -> str:
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = int(sec % 60)
        ms = int(round((sec - int(sec)) * 1000))
        return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"

    lines = ["WEBVTT", ""]
    for c in cues:
        lines.append(str(c.get("index", "")))
        lines.append(f"{fmt(c['start'])} --> {fmt(c['end'])}")
        lines.append(c.get("text", ""))
        lines.append("")
    body = "\n".join(lines)
    return Response(
        content=body, media_type="text/vtt; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{job_id[:8]}.vtt"'},
    )


# ---------------------------------------------------------------------------
# Re-burn with a new template
# ---------------------------------------------------------------------------
@router.post("/{job_id}/reburn")
def reburn(
    job_id: str,
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Re-burn the existing SRT cues with a new template (no re-transcribe)."""
    new_template = payload.get("subtitle_template_id")
    if not new_template:
        raise HTTPException(400, detail="subtitle_template_id required")
    orig = job_service.get_job(job_id, user_id=int(user["id"]))
    if not orig:
        raise HTTPException(404, detail="original job not found")
    if not orig.input_path or not Path(orig.input_path).exists():
        raise HTTPException(404, detail="input file gone")
    new_settings = jload(orig.settings, default={}) or {}
    new_settings["subtitle_template_id"] = new_template
    new_job = job_service.rerun_job(job_id, user_id=int(user["id"]))
    if not new_job:
        raise HTTPException(500, detail="failed to queue re-burn")
    with transaction() as conn:
        conn.execute(
            "UPDATE jobs SET settings_json = ? WHERE id = ?",
            (jdump(new_settings), new_job.id),
        )
    refreshed = job_service.get_job(new_job.id, user_id=int(user["id"]))
    return {
        "ok": True,
        "job_id": new_job.id,
        "message": f"Re-burning with template '{new_template}'",
        "job": (refreshed or new_job).model_dump() if refreshed else None,
    }


# ---------------------------------------------------------------------------
# Downloads
# ---------------------------------------------------------------------------
@router.get("/download/bulk")
def download_bulk_outputs(
    user: Annotated[dict, Depends(get_current_user)],
    ids: str = Query(..., description="Comma-separated job IDs (max 50)"),
) -> Response:
    """Bulk download multiple jobs as a single ZIP."""
    job_ids = [jid.strip() for jid in ids.split(",") if jid.strip()]
    if not job_ids:
        raise HTTPException(400, detail="no job ids provided")
    if len(job_ids) > 50:
        raise HTTPException(400, detail="max 50 jobs per download")
    jobs = []
    skipped = []
    for jid in job_ids:
        job = job_service.get_job(jid, user_id=int(user["id"]))
        if not job:
            skipped.append({"id": jid, "reason": "not found or forbidden"})
            continue
        if job.status != "done":
            skipped.append({"id": jid, "reason": f"status is {job.status}, not done"})
            continue
        if not job.output_paths:
            skipped.append({"id": jid, "reason": "no output files"})
            continue
        jobs.append(job)
    if not jobs:
        raise HTTPException(404, detail="no valid jobs to download")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for job in jobs:
            folder = f"autosu-{job.id[:8]}-{job.input_filename.rsplit('.', 1)[0] if job.input_filename else 'job'}/"
            for p in job.output_paths:
                src = Path(p)
                if not src.exists():
                    continue
                zf.write(src, arcname=folder + src.name)
        manifest = {
            "generated_at": datetime.now().isoformat(),
            "total_jobs": len(jobs),
            "skipped": skipped,
            "jobs": [
                {
                    "id": j.id, "filename": j.input_filename,
                    "size_bytes": j.total_output_bytes, "completed_at": j.finished_at,
                }
                for j in jobs
            ],
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
    buf.seek(0)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return Response(
        content=buf.getvalue(), media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="autosu-bulk-{timestamp}.zip"',
            "X-Bulk-Count": str(len(jobs)),
            "X-Bulk-Skipped": str(len(skipped)),
        },
    )


@router.get("/{job_id}/download")
def download_outputs(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> Response:
    """Download the job's outputs (zip if multiple, single MP4 if one)."""
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(404, detail="job not found")
    if job.status != "done":
        raise HTTPException(409, detail=f"job status is {job.status}, not done")
    if not job.output_paths:
        raise HTTPException(404, detail="no output files")
    if len(job.output_paths) == 1:
        path = Path(job.output_paths[0])
        if not path.exists():
            raise HTTPException(410, detail="output file gone")
        return FileResponse(
            path=str(path), media_type="video/mp4", filename=path.name,
        )
    # Multiple files → zip on the fly
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in job.output_paths:
            src = Path(p)
            if not src.exists():
                continue
            zf.write(src, arcname=src.name)
    buf.seek(0)
    return Response(
        content=buf.getvalue(), media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="autosu-{job_id[:8]}.zip"'},
    )


@router.get("/{job_id}/output/{name}")
def download_single_output(
    job_id: str,
    name: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> FileResponse:
    """Download one specific output file by name."""
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(404, detail="job not found")
    for p in job.output_paths:
        if Path(p).name == name:
            path = Path(p)
            if not path.exists():
                raise HTTPException(410, detail="output file gone")
            return FileResponse(
                path=str(path), media_type="video/mp4", filename=name,
            )
    raise HTTPException(404, detail="output not found")
