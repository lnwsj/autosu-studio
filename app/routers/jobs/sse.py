"""Jobs router — Server-Sent Events (SSE) live progress stream.

GET /api/jobs/{job_id}/events/stream — emits "progress", "event", "finished", "ping"
"""
from __future__ import annotations

import asyncio
import json
import time
from asyncio import CancelledError as _asyncio_cancelled_error
from asyncio import sleep as _asyncio_sleep
from typing import Annotated, AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from ...db import get_connection
from ...services import job_service
from ...security import decode_access_token

router = APIRouter(prefix="/api/jobs")


def _sse(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")


@router.get("/{job_id}/events/stream")
async def stream_events(
    job_id: str,
    request: Request,
    token: str | None = Query(default=None, description="JWT for EventSource (browsers can't set headers)"),
) -> StreamingResponse:
    """Live SSE stream of job progress events."""
    user: dict | None = None
    # 1. Authorization header
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        payload = decode_access_token(auth.split(" ", 1)[1].strip())
        if payload:
            uid = int(payload.get("sub", 0))
            if uid:
                conn = get_connection()
                row = conn.execute(
                    "SELECT id, email, display_name, role, plan, status, created_at, updated_at "
                    "FROM users WHERE id = ?", (uid,),
                ).fetchone()
                if row and str(row["status"]).lower() != "suspended":
                    user = dict(row)
    # 2. ?token= query param
    if not user and token:
        payload = decode_access_token(token)
        if payload:
            uid = int(payload.get("sub", 0))
            if uid:
                conn = get_connection()
                row = conn.execute(
                    "SELECT id, email, display_name, role, plan, status, created_at, updated_at "
                    "FROM users WHERE id = ?", (uid,),
                ).fetchone()
                if row and str(row["status"]).lower() != "suspended":
                    user = dict(row)
    if not user:
        raise HTTPException(status_code=401, detail="unauthorized")
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")

    async def event_gen() -> AsyncGenerator[bytes, None]:
        last_pct = -1
        last_event_id = 0
        last_status = ""
        try:
            while True:
                if await request.is_disconnected():
                    return
                j = job_service.get_job(job_id, user_id=int(user["id"]))
                if not j:
                    yield _sse("error", {"message": "job not found"})
                    return
                if j.progress_pct != last_pct:
                    yield _sse(
                        "progress",
                        {"pct": j.progress_pct, "msg": j.progress_msg, "status": j.status},
                    )
                    last_pct = j.progress_pct
                evs = job_service.get_events(job_id, limit=50)
                for ev in evs:
                    ev_id = int(ev["id"])
                    if ev_id > last_event_id:
                        yield _sse(
                            "event",
                            {
                                "id": ev_id, "ts": ev["ts"],
                                "level": ev["level"], "message": ev["message"],
                            },
                        )
                        last_event_id = ev_id
                if j.status in ("done", "error", "cancelled") and j.status != last_status:
                    yield _sse(
                        "finished",
                        {"status": j.status, "outputs": j.output_paths, "error": j.error},
                    )
                    last_status = j.status
                    return
                last_status = j.status
                yield _sse("ping", {"ts": int(time.time())})
                await _asyncio_sleep(1.0)
        except _asyncio_cancelled_error:
            return

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
