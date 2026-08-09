"""WebSocket helpers for L2/L3 tests.

REG-9: WebSocket auth via query param `?token=...` (browsers can't set headers)
REG-2: WS close(4401/4404) maps to HTTP 403
REG-3: GET without upgrade headers → 404
"""
from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator, Optional


async def ws_connect(
    base_url: str,
    job_id: str,
    token: str,
    timeout: float = 10.0,
) -> tuple:
    """Connect to WebSocket, return (websocket, ready_event).

    Usage:
        ws, _ = await ws_connect(url, job_id, token)
        msg = await ws.recv()
    """
    import websockets
    # http → ws, https → wss
    ws_url = base_url.replace("https://", "wss://").replace("http://", "ws://")
    url = f"{ws_url}/api/ws/jobs/{job_id}?token={token}"
    return await asyncio.wait_for(
        websockets.connect(url, open_timeout=timeout),
        timeout=timeout + 5,
    )


async def collect_ws_events(
    base_url: str,
    job_id: str,
    token: str,
    *,
    max_events: int = 5,
    timeout: float = 30.0,
) -> list[dict]:
    """Connect, collect N events, return as list of parsed dicts."""
    ws, _ = await ws_connect(base_url, job_id, token)
    events = []
    try:
        for _ in range(max_events):
            raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
            events.append(json.loads(raw))
    except asyncio.TimeoutError:
        pass
    finally:
        await ws.close()
    return events


def http_get_ws_no_upgrade(base_url: str, job_id: str, token: str) -> int:
    """REG-3: GET /ws/jobs/{id} without Upgrade header should return 404.

    Returns the HTTP status code.
    """
    import httpx
    r = httpx.get(
        f"{base_url}/api/ws/jobs/{job_id}?token={token}",
        timeout=5,
    )
    return r.status_code
