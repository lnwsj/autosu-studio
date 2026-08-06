"""Owner-scoped video normalization endpoints."""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ..config import PREVIEW_DIR
from ..core.normalize_engine import probe_video, run_normalize
from ..core.normalize_settings import NormalizeSettings, load_normalize_settings, save_normalize_settings
from ..db import _utc_now, jdump, transaction
from ..deps import get_current_user
from ..services import job_service, upload_service
from ..services.upload_service import UploadError


router = APIRouter(prefix="/api/normalize", tags=["normalize"])


def _upload(payload: dict, user: dict):
    upload_id = str(payload.get("upload_id", "")).strip()
    if not upload_id:
        raise HTTPException(status_code=400, detail="upload_id_required")
    try:
        return upload_service.resolve_completed(user_id=int(user["id"]), upload_id=upload_id)
    except UploadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code)


@router.get("/defaults")
def get_defaults(user: Annotated[dict, Depends(get_current_user)]) -> dict:
    return {"settings": load_normalize_settings().to_dict()}


@router.post("/defaults")
def set_defaults(payload: dict, user: Annotated[dict, Depends(get_current_user)]) -> dict:
    if str(user.get("role", "")) != "admin":
        raise HTTPException(status_code=403, detail="admin_required")
    normalized = NormalizeSettings.from_dict(payload.get("settings") or {})
    save_normalize_settings(normalized)
    return {"ok": True, "settings": normalized.to_dict()}


@router.post("/probe")
def probe(payload: dict, user: Annotated[dict, Depends(get_current_user)]) -> dict:
    artifact = _upload(payload, user)
    try:
        metadata = probe_video(artifact.path)
    except Exception:
        raise HTTPException(status_code=422, detail="media_probe_failed")
    return {
        "upload_id": artifact.upload_id,
        "filename": artifact.filename,
        "size_bytes": int(metadata.size_bytes),
        "duration_sec": float(metadata.duration_sec),
        "width": int(metadata.width),
        "height": int(metadata.height),
        "fps": float(metadata.fps),
        "video_codec": metadata.video_codec,
        "audio_codec": metadata.audio_codec,
        "audio_sample_rate": int(metadata.audio_sample_rate),
        "audio_channels": int(metadata.audio_channels),
        "bitrate": int(metadata.bitrate),
    }


@router.post("/preview")
def preview(payload: dict, user: Annotated[dict, Depends(get_current_user)]) -> dict:
    artifact = _upload(payload, user)
    normalized = NormalizeSettings.from_dict(payload.get("settings") or {})
    start = max(0.0, float(normalized.trim_start_sec or 0.0))
    normalized.trim_start_sec = start
    normalized.trim_end_sec = min(
        float(normalized.trim_end_sec) if normalized.trim_end_sec is not None else start + 5.0,
        start + 5.0,
    )
    preview_id = str(uuid.uuid4())
    preview_dir = PREVIEW_DIR / str(int(user["id"]))
    preview_dir.mkdir(parents=True, exist_ok=True)
    output = preview_dir / f"{preview_id}.mp4"
    result = run_normalize(
        input_path=artifact.path,
        output_path=output,
        settings=normalized,
        log=lambda _message: None,
    )
    if not result.get("ok"):
        output.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="preview_render_failed")
    return {
        "preview_id": preview_id,
        "preview_url": f"/api/normalize/preview/{preview_id}",
        "size_bytes": int(result.get("size_out_bytes", 0)),
        "duration_sec": float(result.get("duration_sec", 0)),
        "measurements": result.get("measurements", {}),
    }


@router.get("/preview/{preview_id}")
def get_preview(preview_id: str, user: Annotated[dict, Depends(get_current_user)]) -> FileResponse:
    try:
        canonical = str(uuid.UUID(preview_id))
    except (TypeError, ValueError, AttributeError):
        raise HTTPException(status_code=404, detail="preview_not_found")
    path = PREVIEW_DIR / str(int(user["id"])) / f"{canonical}.mp4"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="preview_not_found")
    return FileResponse(path=str(path), media_type="video/mp4", filename="normalize-preview.mp4")


@router.post("/run")
def run(payload: dict, user: Annotated[dict, Depends(get_current_user)]) -> dict:
    upload_id = str(payload.get("upload_id", "")).strip()
    if not upload_id:
        raise HTTPException(status_code=400, detail="upload_id_required")
    user_id = int(user["id"])
    try:
        artifact = upload_service.claim_for_job(user_id=user_id, upload_id=upload_id)
    except UploadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code)
    normalized = NormalizeSettings.from_dict(payload.get("settings") or {})
    job_id = str(uuid.uuid4())
    now = _utc_now()
    try:
        with transaction() as conn:
            conn.execute(
                "INSERT INTO jobs (id, user_id, mode, status, input_path, input_filename, "
                "input_size, settings_json, created_at) "
                "VALUES (?, ?, 'normalize_only', 'pending', ?, ?, ?, ?, ?)",
                (job_id, user_id, str(artifact.path), artifact.filename, artifact.size, jdump(normalized.to_dict()), now),
            )
            conn.execute(
                "INSERT INTO job_events (job_id, ts, level, message) VALUES (?, ?, 'info', ?)",
                (job_id, now, f"Normalize job created: {artifact.filename}"),
            )
        upload_service.mark_used(user_id=user_id, upload_id=upload_id, job_id=job_id)
    except Exception:
        job_service.cancel_job(job_id, user_id=user_id)
        job_service.delete_job(job_id, user_id=user_id)
        upload_service.release_claim(user_id=user_id, upload_id=upload_id)
        raise
    return {"ok": True, "job_id": job_id, "status": "pending"}


__all__ = ["router"]
