"""Authenticated, owner-scoped chunk upload API."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from ..config import settings
from ..deps import get_current_user
from ..services import upload_service
from ..services.upload_service import UploadError


router = APIRouter(prefix="/api/uploads", tags=["uploads"])


def _http_error(exc: UploadError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.code)


@router.post("/init")
def init_upload(payload: dict, user: Annotated[dict, Depends(get_current_user)]) -> dict:
    try:
        return upload_service.init_upload(
            user_id=int(user["id"]),
            filename=str(payload.get("filename", "")),
            size=int(payload.get("size", 0) or 0),
        )
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="invalid_file_size")
    except UploadError as exc:
        raise _http_error(exc)


@router.post("/{upload_id}/chunk")
async def upload_chunk(
    upload_id: str,
    request: Request,
    index: int,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    content_length = request.headers.get("content-length", "")
    if not content_length.isdigit() or int(content_length) <= 0:
        raise HTTPException(status_code=411, detail="content_length_required")
    if int(content_length) > settings.upload_chunk_bytes:
        raise HTTPException(status_code=413, detail="chunk_too_large")
    body = await request.body()
    try:
        return upload_service.store_chunk(
            user_id=int(user["id"]), upload_id=upload_id, index=index, body=body
        )
    except UploadError as exc:
        raise _http_error(exc)


@router.post("/{upload_id}/complete")
def complete_upload(
    upload_id: str,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    try:
        artifact = upload_service.complete_upload(user_id=int(user["id"]), upload_id=upload_id)
    except UploadError as exc:
        raise _http_error(exc)
    return {
        "upload_id": artifact.upload_id,
        "filename": artifact.filename,
        "size": artifact.size,
        "sha256": artifact.sha256,
        "status": "complete",
    }


@router.delete("/{upload_id}")
def abort_upload(upload_id: str, user: Annotated[dict, Depends(get_current_user)]) -> dict:
    try:
        upload_service.abort_upload(user_id=int(user["id"]), upload_id=upload_id)
    except UploadError as exc:
        raise _http_error(exc)
    return {"ok": True, "aborted": True}
