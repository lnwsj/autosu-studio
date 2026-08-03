"""Realtime pub-sub for live job progress.

Workers call `publish()` whenever they update progress, log an event,
or finish. Connected WebSocket clients subscribe via `subscribe(job_id)`
and get a `asyncio.Queue` per subscription. SSE clients use `iter_events()`.

This is process-local (no Redis) — fine for single-worker. For multi-worker,
swap the in-process dicts for Redis pub/sub.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections import defaultdict
from typing import Any


_JOBS: dict[str, set[asyncio.Queue]] = defaultdict(set)
_JOB_LAST: dict[str, dict[str, Any]] = {}
_LOCK = asyncio.Lock()


async def subscribe(job_id: str) -> asyncio.Queue:
    """Return a queue that will receive all events for this job."""
    q: asyncio.Queue = asyncio.Queue(maxsize=500)
    async with _LOCK:
        _JOBS[job_id].add(q)
        # Replay last known state to the new subscriber
        last = _JOB_LAST.get(job_id)
        if last:
            try:
                q.put_nowait(last)
            except asyncio.QueueFull:
                pass
    return q


async def unsubscribe(job_id: str, q: asyncio.Queue) -> None:
    async with _LOCK:
        if q in _JOBS.get(job_id, set()):
            _JOBS[job_id].discard(q)
            if not _JOBS[job_id]:
                _JOBS.pop(job_id, None)


async def publish(job_id: str, event: dict[str, Any]) -> None:
    """Publish an event to all subscribers of this job (non-blocking)."""
    payload = dict(event)
    payload.setdefault("ts", time.time())
    _JOB_LAST[job_id] = payload
    for q in list(_JOBS.get(job_id, ())):
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            # Slow consumer — drop the oldest, push new
            try:
                q.get_nowait()
                q.put_nowait(payload)
            except Exception:
                pass


def publish_threadsafe(job_id: str, event: dict[str, Any]) -> None:
    """Schedule a publish from a sync context (worker thread).

    The worker thread can't await — we use a fire-and-forget approach by
    creating a small thread that does it. For a single-worker setup this
    is fine; for multi-worker, use Redis.
    """
    import threading as _thr

    def _runner():
        try:
            loop = asyncio.new_event_loop()
            loop.run_until_complete(publish(job_id, event))
            loop.close()
        except Exception:
            pass

    t = _thr.Thread(target=_runner, daemon=True)
    t.start()
    # Don't join — we want fire-and-forget


def encode(event: dict[str, Any]) -> str:
    """Encode an event as a JSON line for WebSocket/SSE."""
    return json.dumps(event, ensure_ascii=False, default=str)
