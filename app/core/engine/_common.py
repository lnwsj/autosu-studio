"""AutoSu engine — common types, helpers, scrubber.

Public:
- LogCallback, CancelCheck type aliases
- _noop, _cancel_false stubs
- _env_flag / _env_int / _env_float env helpers
- _MODEL_SCRUB_MAP + scrub_model_names()
- get_memory_stats() / _format_mem() — GPU + RAM reporting
- get_ffmpeg_path() — ffmpeg binary path (with fallback)
"""
from __future__ import annotations

import os
from typing import Any, Callable

from ...config import APP_DIR  # noqa: F401  (kept for engine compatibility)

LogCallback = Callable[[str], None]
CancelCheck = Callable[[], bool]

# Model name scrub map — keeps AI brand names out of user-facing logs
_MODEL_SCRUB_MAP = {
    "pathumma": "AI",
    "Pathumma": "AI",
    "whisper": "AI",
    "Whisper": "AI",
    "m3": "AI",
    "M3": "AI",
    "MiniMax-M3": "AI",
    "genaipro": "AI",
    "minimax": "AI",
}


def scrub_model_names(msg: str) -> str:
    """Replace internal model names with generic 'AI' in user-facing messages."""
    if not msg:
        return msg
    out = msg
    for needle, repl in _MODEL_SCRUB_MAP.items():
        out = out.replace(needle, repl)
    return out


def _noop(_message: str) -> None:
    return None


def _cancel_false() -> bool:
    return False


def _env_flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        return int(raw)
    except Exception:
        return int(default)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, str(default)).strip()
    try:
        return float(raw)
    except Exception:
        return float(default)


# ----------------------------------------------------------------------------
# Memory stats
# ----------------------------------------------------------------------------
def get_memory_stats() -> dict[str, Any]:
    """Best-effort GPU + RAM stats. Returns {} if torch not available."""
    out: dict[str, Any] = {"gpu": [], "ram_mb": 0}
    try:
        import psutil  # type: ignore
        out["ram_mb"] = int(psutil.Process().memory_info().rss / 1024 / 1024)
    except Exception:
        pass
    try:
        import torch  # type: ignore
        if torch.cuda.is_available():
            for i in range(torch.cuda.device_count()):
                free, total = torch.cuda.mem_get_info(i)
                out["gpu"].append({
                    "idx": i,
                    "name": torch.cuda.get_device_name(i),
                    "free_mb": int(free / 1024 / 1024),
                    "total_mb": int(total / 1024 / 1024),
                })
    except Exception:
        pass
    return out


def _format_mem(stats: dict[str, Any]) -> str:
    if not stats:
        return "no stats"
    ram = stats.get("ram_mb", 0)
    gpus = stats.get("gpu", [])
    if gpus:
        g = gpus[0]
        return f"RAM={ram}MB GPU[{g['idx']}]={g['free_mb']}/{g['total_mb']}MB"
    return f"RAM={ram}MB no-gpu"


# ----------------------------------------------------------------------------
# ffmpeg binary resolution (with fallback shim)
# ----------------------------------------------------------------------------
try:
    from app_new_refacter.utils.ffmpeg import get_ffmpeg_path  # type: ignore
except Exception:  # pragma: no cover
    def get_ffmpeg_path() -> str:  # type: ignore[no-redef]
        return "ffmpeg"
