"""Process-wide FFmpeg concurrency guard.

This module is intentionally outside app_enhanced/app_new_refacter so both
stacks share the same limiter inside a worker or web process.
"""

from __future__ import annotations

import os
import threading
import time
from contextlib import contextmanager
from typing import Iterator

_COND = threading.Condition()
_ACTIVE = 0
_MAX_ACTIVE_SEEN = 0
_TOTAL_ACQUIRED = 0
_TOTAL_WAITED = 0


def get_ffmpeg_global_limit() -> int:
    try:
        return max(1, min(64, int(os.getenv("APP_FFMPEG_GLOBAL_MAX", "3"))))
    except Exception:
        return 3


def get_ffmpeg_guard_snapshot() -> dict:
    with _COND:
        return {
            "active": _ACTIVE,
            "limit": get_ffmpeg_global_limit(),
            "max_active_seen": _MAX_ACTIVE_SEEN,
            "total_acquired": _TOTAL_ACQUIRED,
            "total_waited": _TOTAL_WAITED,
        }


@contextmanager
def acquire_ffmpeg_slot(label: str = "", log_func=None) -> Iterator[dict]:
    global _ACTIVE, _MAX_ACTIVE_SEEN, _TOTAL_ACQUIRED, _TOTAL_WAITED
    waited = False
    started = time.monotonic()
    with _COND:
        while _ACTIVE >= get_ffmpeg_global_limit():
            if not waited and log_func:
                log_func(
                    "[ffmpeg-guard] waiting for slot "
                    f"active={_ACTIVE} limit={get_ffmpeg_global_limit()} label={label}"
                )
            waited = True
            _TOTAL_WAITED += 1
            _COND.wait(timeout=0.25)
        _ACTIVE += 1
        _TOTAL_ACQUIRED += 1
        _MAX_ACTIVE_SEEN = max(_MAX_ACTIVE_SEEN, _ACTIVE)
        snapshot = {
            "active": _ACTIVE,
            "limit": get_ffmpeg_global_limit(),
            "waited": waited,
            "wait_sec": round(time.monotonic() - started, 3),
            "label": label,
        }
        if waited and log_func:
            log_func(
                "[ffmpeg-guard] acquired slot after wait "
                f"wait_sec={snapshot['wait_sec']} active={_ACTIVE} "
                f"limit={snapshot['limit']} label={label}"
            )
    try:
        yield snapshot
    finally:
        with _COND:
            _ACTIVE = max(0, _ACTIVE - 1)
            _COND.notify_all()

