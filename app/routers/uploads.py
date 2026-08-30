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
from ..services import job_service


router = APIRouter(prefix="/api/uploads", tags=["uploads"])

CHUNK_SIZE_DEFAULT = 8 * 1024 * 1024  # 8 MB per chunk
MAX_FILE_SIZE = 500 * 1024 * 1024  # 500 MB hard cap
ALLOWED_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".ts", ".m2ts", ".mts"}

# Per-upload state (in-memory). In production with multiple workers this
# should be moved to Redis or the DB — for now an in-process dict is
# enough since we have a single worker thread.
import threading as _threading
_UPLOAD_STATES: dict[str, dict] = {}
_UPLOAD_STATES_LOCK = _threading.Lock()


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
    # Track cumulative bytes server-side. Without this, a client could
    # call /init with size=1, then upload thousands of chunks unbounded
    # (M8 DoS surface).
    with _UPLOAD_STATES_LOCK:
        _UPLOAD_STATES[upload_id] = {
            "declared_size": size,
            "received_bytes": 0,
            "user_id": int(user["id"]),
        }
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
    # M8: cap cumulative upload size per upload_id. If the client tries
    # to exceed MAX_FILE_SIZE, reject the chunk and abort the upload.
    with _UPLOAD_STATES_LOCK:
        state = _UPLOAD_STATES.get(upload_id)
        if state is None:
            # No init state — could be a stale upload; reject.
            raise HTTPException(status_code=400, detail="upload not initialized")
        if state["user_id"] != int(user["id"]):
            # Don't leak whether upload_id exists for another user.
            raise HTTPException(status_code=404, detail="upload not found")
        new_total = state["received_bytes"] + len(body)
        if new_total > MAX_FILE_SIZE:
            # Clean up state to release the slot.
            _UPLOAD_STATES.pop(upload_id, None)
            raise HTTPException(
                status_code=413,
                detail=f"upload exceeds max size: {new_total} > {MAX_FILE_SIZE}",
            )
        state["received_bytes"] = new_total

    user_id = int(user["id"])
    base_dir = UPLOAD_DIR / str(user_id) / upload_id
    base_dir.mkdir(parents=True, exist_ok=True)
    chunk_path = base_dir / f"chunk_{index:06d}.part"
    chunk_path.write_bytes(body)
    return {
        "upload_id": upload_id,
        "index": index,
        "received": len(body),
        "received_total": new_total,
        "received_at": time.time(),
    }


@router.post("/{upload_id}/complete")
async def complete_upload(
    upload_id: str,
    payload: dict,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Assemble all chunks into the final file and create a new autosu job."""
    user_id = int(user["id"])
    with _UPLOAD_STATES_LOCK:
        state = _UPLOAD_STATES.get(upload_id)
        if state is None or state["user_id"] != user_id:
            raise HTTPException(status_code=404, detail="upload not found")
    base_dir = UPLOAD_DIR / str(user_id) / upload_id
    if not base_dir.exists():
        raise HTTPException(status_code=404, detail="upload not found")
    filename = _safe_filename(str(payload.get("filename", "")))
    settings = dict(payload.get("settings") or {})
    # M13: merge per-user subtitle trim defaults so the job carries a full
    # resolved settings dict (caller-supplied keys win).
    try:
        from . import subtitle_trim as _trim_router
        settings = _trim_router.merge_user_subtitle_trim_settings(user_id, settings)
    except Exception as _exc:  # pragma: no cover
        # Continue with request-supplied settings only.
        pass
    chunks = sorted(base_dir.glob("chunk_*.part"))
    if not chunks:
        raise HTTPException(status_code=400, detail="no chunks uploaded")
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
    try:
        base_dir.rmdir()
    except Exception:
        pass
    # Clear upload state.
    with _UPLOAD_STATES_LOCK:
        _UPLOAD_STATES.pop(upload_id, None)
    # Create job
    job = job_service.create_autosu_job(
        user_id=user_id,
        input_path=str(final_path),
        input_filename=filename,
        input_size=total,
        settings=settings,
    )
    return {
        "job_id": job.id,
        "input_path": str(final_path),
        "filename": filename,
        "size": total,
        "sha256": sha.hexdigest(),
        "job": job.model_dump(),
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
    with _UPLOAD_STATES_LOCK:
        _UPLOAD_STATES.pop(upload_id, None)
    return {"ok": True, "aborted": True}
