"""Export routes — SRT, VTT, MP4 download."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

from ..core.srt import cues_to_srt, cues_to_vtt

router = APIRouter(prefix="/jobs", tags=["exports"])


def _safe(path: str, allowed_dir) -> Path:
    p = Path(path).resolve()
    allowed = Path(allowed_dir).resolve()
    try:
        p.relative_to(allowed)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid path")
    return p


@router.get("/{job_id}/export/srt")
async def export_srt(job_id: str, request: Request):
    store = request.app.state.store
    settings = request.app.state.settings
    job = await store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if job.srt_path and Path(job.srt_path).exists():
        path = _safe(job.srt_path, settings.output_dir)
        return FileResponse(path, media_type="application/x-subrip",
                            filename=f"{Path(job.filename).stem}.srt")
    if job.cues:
        return Response(content=cues_to_srt(job.cues), media_type="application/x-subrip",
                        headers={"Content-Disposition": f'attachment; filename="{job_id}.srt"'})
    raise HTTPException(status_code=404, detail="no cues available")


@router.get("/{job_id}/export/vtt")
async def export_vtt(job_id: str, request: Request):
    store = request.app.state.store
    job = await store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if not job.cues:
        raise HTTPException(status_code=404, detail="no cues available")
    return Response(content=cues_to_vtt(job.cues), media_type="text/vtt",
                    headers={"Content-Disposition": f'attachment; filename="{job_id}.vtt"'})


@router.get("/{job_id}/export/mp4")
async def export_mp4(job_id: str, request: Request):
    store = request.app.state.store
    settings = request.app.state.settings
    job = await store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if not job.output_path or not Path(job.output_path).exists():
        raise HTTPException(status_code=404, detail="output not ready")
    path = _safe(job.output_path, settings.output_dir)
    return FileResponse(path, media_type="video/mp4",
                        filename=f"{Path(job.filename).stem}_subtitled.mp4")
