"""WebSocket router — real-time job progress.

Endpoint: /ws/jobs/{job_id}?token=<jwt>

Server pushes JSON messages:
  {"type": "progress", "pct": 30, "msg": "transcribing", "status": "running", "ts": 1234567890.0}
  {"type": "event", "level": "info", "message": "whisper loaded", "ts": 1234567890.0}
  {"type": "done", "status": "done", "outputs": [...], "ts": 1234567890.0}
  {"type": "error", "status": "error", "message": "...", "ts": 1234567890.0}
  {"type": "ping"} keep-alive every 25s
"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

router = APIRouter()


async def _authenticate(websocket: WebSocket, token: str | None) -> dict | None:
    """Validate JWT for WebSocket (token must be in ?token= query)."""
    if not token:
        return None
    try:
        from ..security import decode_access_token
        from ..db import get_connection

        payload = decode_access_token(token)
        if not payload:
            return None
        uid = int(payload.get("sub", 0))
        if not uid:
            return None
        conn = get_connection()
        row = conn.execute(
            "SELECT id, email, display_name, role, plan, status, created_at, updated_at "
            "FROM users WHERE id = ?", (uid,),
        ).fetchone()
        if not row or str(row["status"]).lower() == "suspended":
            return None
        return dict(row)
    except Exception:
        return None


@router.websocket("/ws/jobs/{job_id}")
async def job_ws(
    websocket: WebSocket,
    job_id: str,
    token: str | None = Query(default=None),
):
    """Real-time job progress WebSocket."""
    user = await _authenticate(websocket, token)
    if not user:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    # Verify ownership before subscribing
    from ..services import job_service
    job = job_service.get_job(job_id, user_id=int(user["id"]))
    if not job:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await websocket.accept()
    # Send initial snapshot
    try:
        await websocket.send_json({
            "type": "snapshot",
            "job": job.model_dump() if hasattr(job, "model_dump") else dict(job),
        })
    except Exception:
        return
    # Subscribe to pub-sub
    from ..realtime import subscribe, unsubscribe
    q = await subscribe(job_id)
    try:
        # Also poll DB every 2s for progress_pct (catches state changes
        # not routed through pub-sub, e.g. direct DB updates)
        last_pct = int(job.progress_pct or 0)
        last_status = str(job.status)
        async def poll_db():
            nonlocal last_pct, last_status
            while True:
                await asyncio.sleep(2.0)
                try:
                    j = job_service.get_job(job_id, user_id=int(user["id"]))
                    if not j:
                        return
                    cur_pct = int(j.progress_pct or 0)
                    cur_status = str(j.status)
                    if cur_pct != last_pct or cur_status != last_status:
                        last_pct = cur_pct
                        last_status = cur_status
                        await websocket.send_json({
                            "type": "progress",
                            "pct": cur_pct,
                            "msg": j.progress_msg or "",
                            "status": cur_status,
                        })
                    if cur_status in ("done", "error", "cancelled"):
                        return
                except Exception:
                    pass
        poll_task = asyncio.create_task(poll_db())
        # Keep-alive + event consumer
        while True:
            try:
                # Wait for either an event from pub-sub OR a keep-alive timeout
                ev = await asyncio.wait_for(q.get(), timeout=25.0)
                await websocket.send_json(ev)
                # If the event says terminal, close
                if ev.get("type") in ("done", "error", "cancelled"):
                    break
            except asyncio.TimeoutError:
                # Keep-alive ping
                try:
                    await websocket.send_json({"type": "ping"})
                except Exception:
                    break
            except WebSocketDisconnect:
                break
            except Exception:
                break
        try:
            poll_task.cancel()
        except Exception:
            pass
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        try:
            await unsubscribe(job_id, q)
        except Exception:
            pass
        try:
            await websocket.close()
        except Exception:
            pass


__all__ = ["router"]
