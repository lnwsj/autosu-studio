"""Job routes — create, list, get, cancel."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Form

from ..core.probe import probe, resolve_ffmpeg, resolve_ffprobe

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/jobs", tags=["jobs"])


async def _save_upload(settings, upload: UploadFile, job_id: str) -> tuple[str, str]:
    safe_name = Path(upload.filename or "video.mp4").name
    suffix = Path(safe_name).suffix.lower() or ".mp4"
    job_dir = settings.upload_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    dest = job_dir / f"input{suffix}"
    size = 0
    with dest.open("wb") as f:
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > settings.max_upload_mb * 1024 * 1024:
                dest.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"file too large (> {settings.max_upload_mb} MB)",
                )
            f.write(chunk)
    if size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="empty file")
    return safe_name, str(dest)


@router.post("")
async def create_job(
    request: Request,
    file: UploadFile = File(...),
    model: str = Form("small"),
    language: str = Form("th"),
    burn: str = Form("true"),
) -> dict:
    settings = request.app.state.settings
    store = request.app.state.store
    runner = request.app.state.runner

    safe_name, dest = await _save_upload(settings, file, "pending")
    job = await store.create(filename=safe_name, video_path=dest)

    ffmpeg_path = ""
    ffprobe_path = ""
    try:
        ffmpeg_path = resolve_ffmpeg(settings.ffmpeg_path)
        ffprobe_path = resolve_ffprobe(settings.ffprobe_path, ffmpeg_path)
    except FileNotFoundError as e:
        await store.update(job.id, state="failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))

    try:
        info = probe(dest, ffmpeg_path=ffmpeg_path, ffprobe_path=ffprobe_path)
        await store.update(
            job.id,
            duration_sec=info.duration_sec,
            has_audio=info.has_audio,
        )
    except Exception as e:
        logger.warning("probe failed for %s: %s", dest, e)

    runner.schedule(
        job_id=job.id,
        video_path=dest,
        model=model,
        language=language,
        burn=(burn.lower() in {"1", "true", "yes", "on"}),
    )

    return {"job_id": job.id, "filename": safe_name}


@router.get("")
async def list_jobs(request: Request) -> dict:
    store = request.app.state.store
    jobs = await store.list()
    summary = []
    for j in jobs:
        d = j.to_dict()
        for k in ("cues", "log"):
            d.pop(k, None)
        summary.append(d)
    return {"jobs": summary}


@router.get("/{job_id}")
async def get_job(job_id: str, request: Request) -> dict:
    store = request.app.state.store
    job = await store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return job.to_dict()


@router.delete("/{job_id}")
async def delete_job(job_id: str, request: Request) -> dict:
    store = request.app.state.store
    job = await store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    await store.update(job_id, state="cancelled")
    for p in (job.video_path, job.srt_path, job.output_path):
        if p:
            try:
                Path(p).unlink(missing_ok=True)
            except Exception:
                pass
    await store.delete(job_id)
    return {"ok": True}
