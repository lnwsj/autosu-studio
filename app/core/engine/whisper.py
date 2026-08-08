"""AutoSu engine — OpenAI Whisper model caching (singleton + idle-unload).

Caches loaded whisper models across requests so we don't re-load 3 GB on
every transcription. Unloads after N seconds idle to free VRAM.

Public:
- _whisper_idle_unload_seconds / _whisper_sweep_interval_seconds
- _whisper_cache_max_models / _whisper_unload_after_run_enabled
- _whisper_cache_snapshot — current cache state for diagnostics
- _whisper_release_cached_models — drop specific cache entries
- _whisper_enforce_cache_limit — drop LRU entries if over cap
- _get_whisper_model_cached — load + cache a whisper model
- _whisper_sweep_idle_models — periodic GC of stale models
"""
from __future__ import annotations

import gc
import time
from typing import Any

from ._common import LogCallback, _env_flag, _env_float, _env_int

_WHISPER_MODEL_CACHE: dict[str, tuple[Any, float]] = {}
_WHISPER_LAST_SWEEP_MONOTONIC: float = 0.0


def _whisper_idle_unload_seconds() -> float:
    return _env_float("APP_WHISPER_IDLE_UNLOAD_SEC", 300.0)


def _whisper_sweep_interval_seconds() -> float:
    return _env_float("APP_WHISPER_SWEEP_INTERVAL_SEC", 30.0)


def _whisper_cache_max_models() -> int:
    return max(1, min(4, _env_int("APP_WHISPER_CACHE_MAX_MODELS", 1)))


def _whisper_unload_after_run_enabled() -> bool:
    return _env_flag("APP_WHISPER_UNLOAD_AFTER_RUN", "1")


def _whisper_cache_snapshot() -> dict[str, Any]:
    now = time.monotonic()
    return {
        "count": len(_WHISPER_MODEL_CACHE),
        "keys": sorted(_WHISPER_MODEL_CACHE.keys()),
        "max_models": _whisper_cache_max_models(),
        "unload_after_run": _whisper_unload_after_run_enabled(),
        "idle_unload_sec": _whisper_idle_unload_seconds(),
        "ages_sec": {
            key: round(max(0.0, now - last_used), 3)
            for key, (_model, last_used) in _WHISPER_MODEL_CACHE.items()
        },
    }


def _whisper_release_cached_models(keys: list[str], *, log: LogCallback, reason: str) -> int:
    keys = [key for key in keys if key in _WHISPER_MODEL_CACHE]
    if not keys:
        return 0
    try:
        import torch as _torch  # type: ignore
    except Exception:
        _torch = None  # type: ignore

    released = 0
    for key in keys:
        model, _ = _WHISPER_MODEL_CACHE.pop(key, (None, 0.0))
        if model is None:
            continue
        try:
            del model
        except Exception:
            pass
        released += 1
    gc.collect()
    if _torch is not None and _torch.cuda.is_available():
        _torch.cuda.empty_cache()
    log(f"[AutoSu] released {released} AI model(s): {reason}")
    return released


def _whisper_enforce_cache_limit(*, keep_key: str, log: LogCallback) -> int:
    """Drop LRU models if we exceed cache cap."""
    max_n = _whisper_cache_max_models()
    if len(_WHISPER_MODEL_CACHE) <= max_n:
        return 0
    candidates = sorted(
        ((k, t) for k, (_, t) in _WHISPER_MODEL_CACHE.items() if k != keep_key),
        key=lambda kt: kt[1],
    )
    to_drop = [k for k, _ in candidates[: max(0, len(_WHISPER_MODEL_CACHE) - max_n)]]
    return _whisper_release_cached_models(to_drop, log=log, reason="cache-limit")


def _get_whisper_model_cached(model_name: str, device: str, log: LogCallback) -> tuple[Any, bool]:
    """Return (model, is_loaded). Loads on first call, caches across."""
    key = f"{model_name}@{device}"
    cur = _WHISPER_MODEL_CACHE.get(key)
    if cur is not None:
        model, _ = cur
        _WHISPER_MODEL_CACHE[key] = (model, time.monotonic())
        _whisper_enforce_cache_limit(keep_key=key, log=log)
        return model, False
    log(f"[AutoSu] loading AI model={model_name} device={device} (cache miss)...")
    t0 = time.monotonic()
    import whisper as _w  # type: ignore
    model = _w.load_model(model_name, device=device)
    dt = time.monotonic() - t0
    _WHISPER_MODEL_CACHE[key] = (model, time.monotonic())
    _whisper_enforce_cache_limit(keep_key=key, log=log)
    log(f"[AutoSu] AI loaded model={model_name} in {dt:.1f}s")
    return model, True


def _whisper_sweep_idle_models(now: float, *, log: LogCallback) -> None:
    """Drop whisper models idle longer than the unload threshold."""
    global _WHISPER_LAST_SWEEP_MONOTONIC
    interval = _whisper_sweep_interval_seconds()
    if now - _WHISPER_LAST_SWEEP_MONOTONIC < interval:
        return
    _WHISPER_LAST_SWEEP_MONOTONIC = now
    idle_threshold = _whisper_idle_unload_seconds()
    if idle_threshold <= 0:
        return
    stale: list[str] = []
    for key, (_model, last_used) in _WHISPER_MODEL_CACHE.items():
        if now - last_used > idle_threshold:
            stale.append(key)
    if stale:
        _whisper_release_cached_models(stale, log=log, reason="idle-unload")
