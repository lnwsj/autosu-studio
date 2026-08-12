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

from ...config import OUTPUT_DIR
from ...core.engine.pipeline import _load_cues_json
from ...core.engine.srt_ass import _sec_to_srt
from ...db import jdump, jload, transaction
from ...deps import get_current_user
from ...services import job_service

router = APIRouter(prefix="/api/jobs")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _job_output_dir(user_id: int, job_id: str) -> Path:
    return OUTPUT_DIR / str(user_id) / job_id


def _find_canonical_srt(out_dir: Path) -> Path | None:
    """Find the engine-written SRT (e.g. ...autosu.srt in withsub/)."""
    withsub = out_dir / "withsub"
    if not withsub.exists():
        return None
    for srt in withsub.glob("*.autosu.srt"):
        return srt
    return None


def _load_job_cues(user_id: int, job_id: str) -> list[tuple[float, float, str]] | None:
    """Load cues for a job, preferring edited over original.

    Returns None if no cues exist. Same pattern as cues.py.
    """
    out_dir = _job_output_dir(user_id, job_id)
    edited = out_dir / "cues_edited.json"
    if edited.exists():
        loaded = _load_cues_json(edited)
        if loaded:
            return [(c[0], c[1], c[2]) for c in loaded]
    srt = _find_canonical_srt(out_dir)
    if srt and srt.exists():
        # Read SRT file, parse cues
        cues: list[tuple[float, float, str]] = []
        try:
            text = srt.read_text(encoding="utf-8", errors="ignore")
            blocks = text.strip().split("\n\n")
            for block in blocks:
                lines = block.strip().split("\n")
                if len(lines) < 3:
                    continue
                # Time line: "00:00:01,000 --> 00:00:04,000"
                time_line = lines[1] if "-->" in lines[1] else lines[0]
                if "-->" not in time_line:
                    continue
                start_str, end_str = time_line.split("-->")
                start = _parse_srt_time(start_str.strip())
                end = _parse_srt_time(end_str.strip())
                text_lines = lines[2:] if "-->" in lines[1] else lines[1:]
                cue_text = "\n".join(text_lines).strip()
                cues.append((start, end, cue_text))
        except Exception:
            return None
        if cues:
            return cues
    return None


def _parse_srt_time(s: str) -> float:
    """Parse 'HH:MM:SS,mmm' to seconds."""
    s = s.replace(",", ".")
    parts = s.split(":")
    h, m, sec = float(parts[0]), float(parts[1]), float(parts[2])
    return h * 3600 + m * 60 + sec


def _cues_to_srt(cues: list[tuple[float, float, str]]) -> str:
    """Render cues as SRT format."""
    rows = []
    for i, (s, e, t) in enumerate(cues, 1):
        rows.append(f"{i}\n{_sec_to_srt(s)} --> {_sec_to_srt(e)}\n{t}\n")
    return "\n".join(rows)


def _cues_to_vtt(cues: list[tuple[float, float, str]]) -> str:
    """Render cues as WebVTT format."""
    rows = ["WEBVTT", ""]
    for i, (s, e, t) in enumerate(cues, 1):
        rows.append(f"{i}")
        rows.append(f"{_sec_to_srt(s).replace(',', '.')} --> {_sec_to_srt(e).replace(',', '.')}")
        rows.append(t)
        rows.append("")
    return "\n".join(rows)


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
    """Download the SRT cues as a file (D13 fix: render from cues, not removed service)."""
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(404, detail="job not found")
    cues = _load_job_cues(int(user["id"]), job_id)
    if not cues:
        raise HTTPException(404, detail="no SRT cues for this job")
    body = _cues_to_srt(cues)
    return Response(
        content=body, media_type="application/x-subrip",
        headers={"Content-Disposition": f'attachment; filename="{job_id[:8]}.srt"'},
    )


@router.get("/{job_id}/export.vtt")
def export_vtt(
    job_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> Response:
    """Download the SRT cues converted to WebVTT (D13 fix)."""
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(404, detail="job not found")
    cues = _load_job_cues(int(user["id"]), job_id)
    if not cues:
        raise HTTPException(404, detail="no SRT cues for this job")
    body = _cues_to_vtt(cues)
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
