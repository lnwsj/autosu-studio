"""Subtitle edit + re-burn routes."""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Body
from pydantic import BaseModel

from ..core.burn import burn_subtitles
from ..core.probe import resolve_ffmpeg
from ..core.srt import cues_to_srt

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/jobs", tags=["subtitles"])


class CuesUpdate(BaseModel):
    cues: list[dict]


@router.get("/{job_id}/cues")
async def get_cues(job_id: str, request: Request) -> dict:
    store = request.app.state.store
    job = await store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return {"job_id": job_id, "cues": job.cues}


@router.put("/{job_id}/cues")
async def update_cues(job_id: str, request: Request, payload: CuesUpdate) -> dict:
    settings = request.app.state.settings
    store = request.app.state.store
    job = await store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")

    cues = payload.cues
    srt_path = str(settings.output_dir / f"{job_id}.srt")
    Path(srt_path).write_text(cues_to_srt(cues), encoding="utf-8")

    await store.update(
        job_id,
        cues=cues,
        srt_path=srt_path,
        cue_count=len(cues),
        state="re_burning",
        progress=0.7,
        stage="re-burning",
    )
    await store.log_line(job_id, f"cues updated, re-burn {len(cues)} cues")

    if not job.video_path:
        return {"ok": True, "note": "cues saved (no video to burn)"}

    try:
        ffmpeg = resolve_ffmpeg(settings.ffmpeg_path)
    except FileNotFoundError as e:
        await store.update(job_id, state="failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))

    ass_template = Path(__file__).resolve().parent.parent / "templates" / "burn.ass"
    output_path = str(settings.output_dir / f"{job_id}.mp4")

    async def burn_in_bg() -> None:
        def on_pct(p: float, m: str) -> None:
            import asyncio
            asyncio.create_task(store.update(
                job_id, progress=0.7 + 0.3 * p, stage="re-burning", message=m,
            ))
        try:
            await burn_subtitles(
                video_path=job.video_path,
                cues=cues,
                output_path=output_path,
                ffmpeg_path=ffmpeg,
                ass_template=ass_template,
                progress=on_pct,
            )
            await store.update(
                job_id, state="done", progress=1.0, stage="done",
                output_path=output_path,
            )
        except Exception as e:
            await store.update(job_id, state="failed", error=f"re-burn: {e}")

    import asyncio
    asyncio.create_task(burn_in_bg())
    return {"ok": True, "job_id": job_id, "state": "re_burning"}
