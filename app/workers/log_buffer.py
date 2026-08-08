"""Job worker — module-level log buffer for batched DB writes.

Avoids the ~2.2s per-event overhead from 3 separate DB ops
(INSERT + SELECT + UPDATE) when jobs log 100+ events.

Public API:
- ``log_buffer_append(job_id, msg)`` — add an event to the buffer
- ``log_buffer_size()`` — number of pending events
- ``log_buffer_drain()`` — flush + return pending events
- ``update_progress_throttled(job_id, pct, msg)`` — only writes if pct increased
"""
from __future__ import annotations

import threading

_log_buffers: dict[str, list[str]] = {}
_log_lock = threading.Lock()
_last_pct: dict[str, int] = {}


def log_buffer_append(job_id: str, msg: str) -> None:
    with _log_lock:
        _log_buffers.setdefault(job_id, []).append(msg)


def log_buffer_size() -> int:
    if not _log_buffers:
        return 0
    with _log_lock:
        return sum(len(v) for v in _log_buffers.values())


def log_buffer_drain() -> list[tuple[str, str]]:
    """Drain all buffers. Returns list of (job_id, message) tuples."""
    with _log_lock:
        all_events: list[tuple[str, str]] = []
        for jid, msgs in list(_log_buffers.items()):
            for m in msgs:
                all_events.append((jid, m))
        _log_buffers.clear()
    return all_events


def update_progress_throttled(job_id: str, pct: int, msg: str) -> None:
    """Update progress only if pct increased (avoid redundant DB writes)."""
    from ..services import job_service as _js
    cur = _last_pct.get(job_id, 0)
    if pct <= cur:
        return
    _last_pct[job_id] = pct
    try:
        _js.update_progress(job_id, pct=pct, msg=msg)
    except Exception:
        pass
