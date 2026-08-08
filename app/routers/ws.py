"""WebSocket router — real-time job progress.

GET /ws/jobs/{job_id}?token=...

Replaces the polling /api/jobs/{job_id}/events/stream with proper
bidirectional WebSocket. Clients receive:
- progress: {type, pct, msg, ts}
- event: {type, level, msg, ts}
- done/error: terminal state
- ping: keepalive every 20s
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from ..db import get_connection
from ..realtime import encode, subscribe, unsubscribe
from ..security import decode_access_token

router = APIRouter()


@router.websocket("/ws/jobs/{job_id}")
async def ws_job_progress(
    websocket: WebSocket,
    job_id: str,
    token: str | None = Query(default=None),
):
    """WebSocket stream for job progress.

    Browser usage:
    ```js
    const ws = new WebSocket(`wss://host/ws/jobs/${jobId}?token=${jwt}`);
    ws.onmessage = (e) => { const ev = JSON.parse(e.data); ... };
    ```

    Auth: token query param (WebSocket can't set headers in browsers).
    Falls back to allow on server-level if guest session cookie present.
    """
    # Auth check
    user: dict | None = None
    if token:
        payload = decode_access_token(token)
        if payload:
            uid = int(payload.get("sub", 0) or 0)
            if uid:
                conn = get_connection()
                row = conn.execute(
                    "SELECT id, role, plan, status FROM users WHERE id = ?", (uid,),
                ).fetchone()
                if row and str(row["status"]).lower() != "suspended":
                    user = dict(row)

    # Check session cookie if no token (only works for same-origin WS)
    if not user:
        cookie = websocket.cookies.get("autosu_session")
        if cookie:
            try:
                from itsdangerous import URLSafeTimedSerializer
                # Same format as the cookie set on login
                import os
                s = URLSafeTimedSerializer(os.environ.get("AUTOSU_JWT_SECRET", "dev-secret"))
                data = s.loads(cookie, max_age=30 * 24 * 3600)
                if data and "uid" in data:
                    uid = int(data["uid"])
                    row = conn.execute(
                        "SELECT id, role, plan, status FROM users WHERE id = ?", (uid,),
                    ).fetchone()
                    if row and str(row["status"]).lower() != "suspended":
                        user = dict(row)
            except Exception:
                pass

    if not user:
        await websocket.close(code=4401, reason="auth_required")
        return

    # Verify job ownership
    conn = get_connection()
    job = conn.execute(
        "SELECT id, user_id, status FROM jobs WHERE id = ?", (job_id,),
    ).fetchone()
    if not job:
        await websocket.close(code=4404, reason="job_not_found")
        return
    if str(job["user_id"]) != str(user["id"]) and user.get("role") != "admin":
        await websocket.close(code=4403, reason="forbidden")
        return

    await websocket.accept()

    # Subscribe to realtime bus
    q = await subscribe(job_id)
    last_ping = time.time()

    # Send initial state
    try:
        await websocket.send_text(encode({
            "type": "ready",
            "job_id": job_id,
            "status": job["status"],
            "ts": time.time(),
        }))
    except Exception:
        await unsubscribe(job_id, q)
        return

    try:
        while True:
            # Check for keepalive / data from client
            try:
                # Wait for either: incoming message (recv) OR event from queue (q.get)
                # Use wait_for with short timeout to peek both
                receiver = asyncio.create_task(websocket.receive_text())
                producer = asyncio.create_task(q.get())
                done, pending = await asyncio.wait(
                    {receiver, producer},
                    timeout=20.0,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()

                if receiver in done and not receiver.cancelled():
                    try:
                        msg = receiver.result()
                        if msg == "ping":
                            await websocket.send_text(encode({"type": "pong", "ts": time.time()}))
                        elif msg == "close":
                            break
                    except WebSocketDisconnect:
                        break
                elif producer in done and not producer.cancelled():
                    try:
                        event = producer.result()
                        await websocket.send_text(encode(event))
                    except Exception:
                        pass
                else:
                    # Timeout — send ping
                    await websocket.send_text(encode({"type": "ping", "ts": time.time()}))
                    last_ping = time.time()
            except WebSocketDisconnect:
                break
            except Exception as e:
                # Connection error
                break
    except WebSocketDisconnect:
        pass
    finally:
        await unsubscribe(job_id, q)
        try:
            await websocket.close()
        except Exception:
            pass


@router.websocket("/ws/health")
async def ws_health(websocket: WebSocket):
    """Simple health-check WS for monitoring."""
    await websocket.accept()
    await websocket.send_text(json.dumps({"status": "ok", "ts": time.time()}))
    await websocket.close()
