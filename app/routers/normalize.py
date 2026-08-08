"""Normalize router — /api/normalize/{probe, preview, run}

Lets users normalize videos (resolution, fps, audio, color, trim) and
queue a normalize job that the worker picks up. The normalized MP4
can then be used as input to a subtitle job.
"""
from __future__ import annotations

import shutil
import time
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from ..config import DATA_DIR, OUTPUT_DIR, UPLOAD_DIR
from ..core.normalize_engine import probe_video, run_normalize
from ..core.normalize_settings import (
    NormalizeSettings,
    load_normalize_settings,
    save_normalize_settings,
)
from ..db import _utc_now, get_connection, jdump, transaction
from ..deps import get_current_user
from ..services import job_service

router = APIRouter(prefix="/api/normalize", tags=["normalize"])

# Preview files are written here so they can be served by the
# `/preview/{path}` static mount (see app/main.py). Filenames are random
# UUIDs — no user-supplied input — so the mount is safe to expose.
PREVIEW_DIR = DATA_DIR / "normalize_preview"
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)


@router.get("/defaults")
def get_defaults(user: Annotated[dict, Depends(get_current_user)]) -> dict:
    s = load_normalize_settings()
    return {"settings": s.to_dict()}


@router.post("/defaults")
def set_defaults(
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    s = NormalizeSettings.from_dict(payload.get("settings") or {})
    save_normalize_settings(s)
    return {"ok": True, "settings": s.to_dict()}


def _resolve_user_file(user: dict, file_ref: str) -> Path | None:
    """Resolve a file reference (path or upload_id) to an actual file under the user's dir.

    The frontend passes `input_path` from the upload complete response (which is the
    full server path). We verify the file is under the user's uploads dir to prevent
    arbitrary file access.
    """
    upload_root = (UPLOAD_DIR / str(user["id"])).resolve()
    if not upload_root.exists():
        return None
    # If looks like a path, try directly
    p = Path(file_ref)
    if p.is_absolute():
        try:
            p_res = p.resolve()
            # Sandbox check: must be under upload_root or outputs
            for allowed_root in (upload_root, (OUTPUT_DIR / str(user["id"])).resolve()):
                if str(p_res).startswith(str(allowed_root)) and p_res.exists() and p_res.is_file():
                    return p_res
        except Exception:
            pass
    # If just a filename or uuid, search
    if file_ref:
        for d in upload_root.iterdir():
            if not d.is_dir():
                continue
            for f in d.iterdir():
                if f.is_file() and (f.name == file_ref or f.stem == file_ref):
                    return f.resolve()
    return None


@router.post("/probe")
def probe(
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Probe a file and return stream metadata. file_ref = input_path from upload complete."""
    file_ref = payload.get("input_path") or payload.get("upload_id")
    if not file_ref:
        raise HTTPException(400, detail="input_path or upload_id required")
    src = _resolve_user_file(user, file_ref)
    if not src:
        raise HTTPException(404, detail=f"file not found: {file_ref}")
    try:
        p = probe_video(src)
    except Exception as e:
        raise HTTPException(500, detail=f"probe failed: {e}")
    return {
        "input_path": str(src),
        "size_bytes": int(p.size_bytes),
        "duration_sec": float(p.duration_sec),
        "width": int(p.width),
        "height": int(p.height),
        "fps": float(p.fps),
        "video_codec": p.video_codec,
        "audio_codec": p.audio_codec,
        "audio_sample_rate": int(p.audio_sample_rate),
        "audio_channels": int(p.audio_channels),
        "bitrate": int(p.bitrate),
    }


@router.post("/preview")
def preview(
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Render a 5s preview with the requested settings applied."""
    file_ref = payload.get("input_path") or payload.get("upload_id")
    if not file_ref:
        raise HTTPException(400, detail="input_path or upload_id required")
    src = _resolve_user_file(user, file_ref)
    if not src:
        raise HTTPException(404, detail=f"file not found: {file_ref}")
    settings = NormalizeSettings.from_dict(payload.get("settings") or {})
    if settings.trim_start_sec == 0.0 and settings.trim_end_sec is None:
        settings.trim_end_sec = 5.0
    else:
        settings.trim_end_sec = min(
            settings.trim_end_sec if settings.trim_end_sec is not None else 5.0,
            5.0,
        )

    # SECURITY FIX (2026-08-08): write the preview file under DATA_DIR/normalize_preview
    # so it can be served via the `/preview/` static mount (browser cannot play
    # `file://` URLs from a web page). Old `/tmp` path was also broken on Windows.
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"norm_{uuid.uuid4().hex}.mp4"
    out = PREVIEW_DIR / filename
    result = run_normalize(
        input_path=src,
        output_path=out,
        settings=settings,
        log=lambda m: print(f"[normalize.preview] {m}", flush=True),
    )
    if not result.get("ok"):
        try:
            out.unlink(missing_ok=True)
        except Exception:
            pass
        raise HTTPException(500, detail=result.get("error", "preview failed"))
    return {
        # `preview_url` is what the <video> src must point at (browser-playable).
        # `preview_path` is kept for backward compat / debugging.
        "preview_url": f"/preview/normalize_preview/{filename}",
        "preview_path": str(out),
        "size_bytes": int(result.get("size_out_bytes", 0)),
        "duration_sec": float(result.get("duration_sec", 0)),
        "measurements": result.get("measurements", {}),
    }


@router.post("/run")
def run(
    payload: dict,
    request: Request,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Queue a normalize job. payload = {input_path, settings, filename?}."""
    file_ref = payload.get("input_path") or payload.get("upload_id")
    if not file_ref:
        raise HTTPException(400, detail="input_path or upload_id required")
    src = _resolve_user_file(user, file_ref)
    if not src:
        raise HTTPException(404, detail=f"file not found: {file_ref}")
    settings = NormalizeSettings.from_dict(payload.get("settings") or {})

    job_id = str(uuid.uuid4())
    now = _utc_now()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO jobs (id, user_id, mode, status, input_path, input_filename, "
            "input_size, settings_json, created_at) "
            "VALUES (%s, %s, 'normalize_only', 'pending', %s, %s, %s, %s, %s)",
            (job_id, int(user["id"]), str(src), src.name,
             int(src.stat().st_size), jdump(settings.to_dict()), now),
        )
        conn.execute(
            "INSERT INTO job_events (job_id, ts, level, message) VALUES (%s, %s, 'info', %s)",
            (job_id, now, f"Normalize job created: {src.name}"),
        )
    return {"ok": True, "job_id": job_id}


__all__ = ["router"]
