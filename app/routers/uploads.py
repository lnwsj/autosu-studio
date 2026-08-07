"""
Uploads router — chunked file upload for autosu_only jobs.

Flow:
  1. POST /api/uploads/init {filename, size} → {upload_id, chunk_size}
  2. POST /api/uploads/{upload_id}/chunk?index=N (raw body) → {received}
  3. POST /api/uploads/{upload_id}/complete → {job_id, input_path, ...}

A single file becomes one job. The file is stored under
  data/uploads/{user_id}/{job_id}/{filename}
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

from ..config import UPLOAD_DIR
from ..deps import get_current_user
from ..services import job_service, ratelimit_service


router = APIRouter(prefix="/api/uploads", tags=["uploads"])

CHUNK_SIZE_DEFAULT = 8 * 1024 * 1024  # 8 MB per chunk
MAX_FILE_SIZE = 500 * 1024 * 1024  # 500 MB hard cap
ALLOWED_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".ts", ".m2ts", ".mts"}


def _safe_filename(name: str) -> str:
    raw = Path(str(name or "")).name.strip()
    if not raw:
        return f"upload_{int(time.time())}.mp4"
    # Keep alnum, dot, dash, underscore, space
    safe = "".join(c if (c.isalnum() or c in "-_. ") else "_" for c in raw).strip(" .")
    return safe or f"upload_{int(time.time())}.mp4"


@router.post("/init")
def init_upload(
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Allocate an upload_id and return chunk_size + max_size."""
    filename = _safe_filename(str(payload.get("filename", "")))
    size = int(payload.get("size", 0) or 0)
    if size <= 0:
        raise HTTPException(status_code=400, detail="size must be > 0")
    if size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"file too large: {size} > {MAX_FILE_SIZE}",
        )
    ext = Path(filename).suffix.lower()
    if ext and ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail=f"extension {ext} not allowed")
    upload_id = str(uuid.uuid4())
    return {
        "upload_id": upload_id,
        "chunk_size": CHUNK_SIZE_DEFAULT,
        "max_size": MAX_FILE_SIZE,
        "filename_hint": filename,
    }


@router.post("/init")
def init_upload(
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Allocate an upload_id and return chunk_size + max_size."""
    filename = _safe_filename(str(payload.get("filename", "")))
    size = int(payload.get("size", 0) or 0)
    if size <= 0:
        raise HTTPException(status_code=400, detail="size must be > 0")
    if size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"file too large: {size} > {MAX_FILE_SIZE}",
        )
    ext = Path(filename).suffix.lower()
    if ext and ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail=f"extension {ext} not allowed")
    upload_id = str(uuid.uuid4())
    return {
        "upload_id": upload_id,
        "chunk_size": CHUNK_SIZE_DEFAULT,
        "max_size": MAX_FILE_SIZE,
        "filename_hint": filename,
    }


@router.post("/{upload_id}/chunk")
async def upload_chunk(
    upload_id: str,
    request: Request,
    index: int = 0,
    user: Annotated[dict, Depends(get_current_user)] = ...,  # type: ignore[assignment]
) -> dict:
    """Receive one raw chunk. Caller controls ordering via index."""
    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail="empty chunk")
    # Store chunks in a flat file with offsets
    user_id = int(user["id"])
    base_dir = UPLOAD_DIR / str(user_id) / upload_id
    base_dir.mkdir(parents=True, exist_ok=True)
    chunk_path = base_dir / f"chunk_{index:06d}.part"
    chunk_path.write_bytes(body)
    return {
        "upload_id": upload_id,
        "index": index,
        "received": len(body),
        "received_at": time.time(),
    }


@router.post("/{upload_id}/complete")
async def complete_upload(
    upload_id: str,
    payload: dict,
    request: Request,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Assemble all chunks into the final file and create a new autosu job."""
    user_id = int(user["id"])

    # ---- Rate limit: guest = 5/day, free user = 50/day, pro/admin = unlimited
    rate_state = ratelimit_service.enforce_rate_limit(user)

    base_dir = UPLOAD_DIR / str(user_id) / upload_id
    if not base_dir.exists():
        raise HTTPException(status_code=404, detail="upload not found")
    filename = _safe_filename(str(payload.get("filename", "")))
    settings = dict(payload.get("settings") or {})
    # Assemble chunks in order
    chunks = sorted(base_dir.glob("chunk_*.part"))
    if not chunks:
        raise HTTPException(status_code=400, detail="no chunks uploaded")
    # Pre-allocate the job_id so the final path is stable
    job_id = str(uuid.uuid4())
    final_dir = UPLOAD_DIR / str(user_id) / job_id
    final_dir.mkdir(parents=True, exist_ok=True)
    final_path = final_dir / filename
    total = 0
    sha = hashlib.sha256()
    with final_path.open("wb") as out:
        for c in chunks:
            data = c.read_bytes()
            out.write(data)
            sha.update(data)
            total += len(data)
            c.unlink(missing_ok=True)
    # remove the upload_id dir
    try:
        base_dir.rmdir()
    except Exception:
        pass
    # Optional batch_id (created by client for grouping)
    batch_id = str(payload.get("batch_id") or "").strip()

    # Capture client IP (best-effort — works behind Cloudflare/nginx)
    client_ip = (
        request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        or request.headers.get("x-real-ip", "").strip()
        or (request.client.host if request.client else "")
    )[:64]

    # Create job (includes rate-limit metadata in settings_json)
    settings_with_meta = dict(settings)
    settings_with_meta["_rate_limit"] = {
        "tier": rate_state["tier"],
        "limit": rate_state["limit"],
        "used_after": rate_state["used"] + 1,
        "remaining_after": max(rate_state["remaining"] - 1, 0),
    }
    job = job_service.create_autosu_job(
        user_id=user_id,
        input_path=str(final_path),
        input_filename=filename,
        input_size=total,
        settings=settings_with_meta,
        batch_id=batch_id,
        client_ip=client_ip,
    )

    # If part of a batch, update batch stats
    if batch_id:
        try:
            from ..services import batch_service
            batch_service.update_batch_stats(batch_id)
        except Exception:
            pass
    return {
        "job_id": job.id,
        "input_path": str(final_path),
        "filename": filename,
        "size": total,
        "sha256": sha.hexdigest(),
        "job": job.model_dump(),
        "rate_limit": {
            "tier": rate_state["tier"],
            "limit": rate_state["limit"],
            "used": rate_state["used"] + 1,
            "remaining": max(rate_state["remaining"] - 1, 0),
            "resets_at": rate_state["resets_at"],
        },
    }


@router.delete("/{upload_id}")
def abort_upload(
    upload_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    user_id = int(user["id"])
    base_dir = UPLOAD_DIR / str(user_id) / upload_id
    if base_dir.exists():
        shutil.rmtree(base_dir, ignore_errors=True)
    return {"ok": True, "aborted": True}
