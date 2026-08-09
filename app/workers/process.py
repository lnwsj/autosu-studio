"""Job worker — process a single job (autosu path + normalize path).

This module contains the heavy per-job logic that was previously
inline in ``JobWorker._process``. Splitting it out keeps each file
under the 300 LoC target.
"""
from __future__ import annotations

import json
import logging
import time
import traceback
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..config import OUTPUT_DIR
from ..core.autosu_settings import AutoSuSettings, load_autosu_settings
from ..services import job_service
from .log_buffer import (
    log_buffer_append,
    log_buffer_drain,
    log_buffer_size,
    update_progress_throttled,
)

logger = logging.getLogger("autosu.worker")


# ---------------------------------------------------------------------------
# Realtime notifications (WebSocket)
# ---------------------------------------------------------------------------
def _notify_done(job_id: str, status: str, **extra: Any) -> None:
    """Notify WebSocket subscribers of terminal state change."""
    try:
        from ..realtime import publish_threadsafe
        publish_threadsafe(job_id, {
            "type": "done" if status == "done" else "error",
            "status": status,
            "ts": time.time(),
            **extra,
        })
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Flush helper
# ---------------------------------------------------------------------------
def flush_log_buffer(job_id: str) -> None:
    """Flush all buffered events in a single transaction."""
    events = log_buffer_drain()
    if not events:
        return
    try:
        # Filter to events for this job only
        my_events = [m for jid, m in events if jid == job_id]
        if my_events:
            job_service.append_events_batch(job_id, my_events)
    except Exception:
        # Fallback: one-by-one
        for _, m in events:
            try:
                job_service.append_event(job_id, m)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# AutoSu (subtitle) job path
# ---------------------------------------------------------------------------
def process_autosu_job(job_row: dict) -> None:
    """Run the autosu engine on a claimed job."""
    from ..core.autosu_engine import run_autosu_on_outputs, scrub_model_names

    job_id = str(job_row["id"])
    user_id = int(job_row["user_id"])
    input_path = str(job_row["input_path"])
    input_filename = str(job_row.get("input_filename", ""))
    # settings override
    try:
        overrides = json.loads(str(job_row.get("settings_json", "{}")))
    except Exception:
        overrides = {}
    base = load_autosu_settings()
    # AutoSuSettings uses slots=True — use asdict
    merged_kwargs = asdict(base)
    for k, v in (overrides or {}).items():
        if k in merged_kwargs:
            merged_kwargs[k] = v
    try:
        job_settings = AutoSuSettings(**merged_kwargs)
    except Exception as exc:
        err = f"invalid settings override: {exc}"
        job_service.append_event(job_id, err, level="error")
        job_service.fail_job(job_id, error=err)
        return
    out_dir = OUTPUT_DIR / str(user_id) / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    job_service.append_event(job_id, f"Engine start: {input_filename}")
    job_service.update_progress(job_id, pct=1, msg="Starting engine")
    cancelled = {"flag": False}

    def _on_log(msg: str) -> None:
        msg = scrub_model_names(msg)
        log_buffer_append(job_id, msg)
        if log_buffer_size() >= 10:
            flush_log_buffer(job_id)
        m = (msg or "").lower()
        new_pct = None
        phase = None
        if "transcrib" in m or "asr" in m or "transcribe audio" in m:
            new_pct = 30
            phase = "transcribe"
        elif "spellfix" in m:
            new_pct = 60
            phase = "spellfix"
        elif "burn" in m or "encode" in m or "render" in m or "ffmpeg burn attempt" in m:
            new_pct = 80
            phase = "burn"
        elif "done" in m or "completed" in m or "wrote" in m or "ffmpeg burn finished" in m:
            new_pct = 99
            phase = "done"
        if new_pct is not None:
            update_progress_throttled(job_id, new_pct, msg)
            # Publish to WebSocket subscribers (non-blocking)
            try:
                from ..realtime import publish_threadsafe
                publish_threadsafe(job_id, {
                    "type": "progress",
                    "pct": new_pct,
                    "phase": phase,
                    "msg": msg[:200],
                    "ts": time.time(),
                })
            except Exception:
                pass
        # Always publish log events to subscribers
        try:
            from ..realtime import publish_threadsafe
            publish_threadsafe(job_id, {
                "type": "log",
                "level": "info",
                "msg": msg[:300],
                "ts": time.time(),
            })
        except Exception:
            pass

    def _is_cancelled() -> bool:
        if cancelled["flag"]:
            return True
        j = job_service.get_job(job_id, user_id=user_id)
        return bool(j and j.status == "cancelled")

    _last_cancel_check: float = 0.0

    def _is_cancelled_throttled() -> bool:
        """cancel check throttled to every 2s (not time-critical)."""
        nonlocal _last_cancel_check
        now = time.time()
        if now - _last_cancel_check < 2.0:
            return cancelled["flag"]
        _last_cancel_check = now
        return _is_cancelled()

    # Check for edited cues (from the in-browser subtitle editor)
    # If present, skip ASR and re-burn with the edited cues.
    preset_cues = None
    cues_edited_path = out_dir / "cues_edited.json"
    if cues_edited_path.exists():
        try:
            from ..core.engine.pipeline import _load_cues_json
            loaded = _load_cues_json(cues_edited_path)
            if loaded:
                preset_cues = loaded
                job_service.append_event(
                    job_id,
                    f"Using {len(loaded)} edited cues (skipping ASR)",
                )
                _on_log(f"[AutoSu] cues_edited.json: {len(loaded)} cues loaded")
        except Exception as _cuex:
            job_service.append_event(
                job_id, f"Failed to load cues_edited.json: {_cuex}", level="error"
            )
    # Locate the canonical cues.json (written by the engine in withsub/)
    cues_json_path: Path | None = None
    for candidate in sorted((out_dir / "withsub").glob("*.autosu.cues.json")):
        cues_json_path = candidate
        break
    if cues_json_path is None and preset_cues is None:
        # No cues.json yet (re-burn without prior cues_edited.json)
        job_service.append_event(
            job_id,
            "No cues available — re-transcribe required. "
            "Use 'Re-transcribe' retry, or use the Subtitle Editor to provide cues.",
            level="warn",
        )

    try:
        result = run_autosu_on_outputs(
            [input_path],
            job_settings,
            output_root=out_dir,
            log_cb=_on_log,
            cancel_check=_is_cancelled_throttled,
            preset_cues=preset_cues,
        )
    except Exception as exc:
        err = f"engine crashed: {exc}\n{traceback.format_exc()[:1000]}"
        flush_log_buffer(job_id)
        job_service.append_event(job_id, err, level="error")
        job_service.fail_job(job_id, error=err)
        _notify_done(job_id, "error", error=err)
        return
    flush_log_buffer(job_id)
    if _is_cancelled():
        for p in (result.get("outputs") or []):
            try:
                Path(str(p)).unlink(missing_ok=True)
            except Exception:
                pass
        _notify_done(job_id, "cancelled", error="Job was cancelled")
        return
    outputs = [str(p) for p in (result.get("outputs") or []) if str(p or "").strip()]
    errors = [str(e) for e in (result.get("errors") or []) if str(e).strip()]
    if not outputs:
        err = errors[0] if errors else "no output produced (engine returned 0 files)"
        job_service.fail_job(job_id, error=err)
        _notify_done(job_id, "error", error=err)
        return
    total_bytes = 0
    for p in outputs:
        try:
            total_bytes += Path(p).stat().st_size
        except Exception:
            pass
    job_service.complete_job(
        job_id, output_paths=outputs, total_output_bytes=total_bytes,
    )
    job_service.append_event(
        job_id, f"Done: {len(outputs)} file(s), {total_bytes} bytes"
    )
    # Notify WebSocket subscribers
    try:
        from ..realtime import publish_threadsafe
        publish_threadsafe(job_id, {
            "type": "done",
            "status": "done",
            "outputs": outputs,
            "total_bytes": total_bytes,
            "ts": time.time(),
        })
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Normalize-only job path
# ---------------------------------------------------------------------------
def process_normalize_job(job_row: dict) -> None:
    """Run the normalize engine on a claimed job."""
    from ..core.autosu_engine import scrub_model_names
    from ..core.normalize import NormalizeSettings, run_normalize

    job_id = str(job_row["id"])
    user_id = int(job_row["user_id"])
    input_path = str(job_row["input_path"])
    input_filename = str(job_row.get("input_filename", ""))
    try:
        _raw = job_row.get("settings_json", "{}") or "{}"
        _ovr = json.loads(str(_raw)) if _raw else {}
    except Exception:
        _ovr = {}
    try:
        ns = NormalizeSettings.from_dict(_ovr or {})
    except Exception as exc:
        err = f"invalid normalize settings: {exc}"
        job_service.append_event(job_id, err, level="error")
        job_service.fail_job(job_id, error=err)
        return
    out_dir = OUTPUT_DIR / str(user_id) / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{Path(input_path).stem}.normalized.mp4"
    job_service.append_event(job_id, f"Normalize start: {input_filename}")
    job_service.update_progress(job_id, pct=10, msg="Probing input")

    def _on_log_norm(msg: str) -> None:
        job_service.append_event(job_id, scrub_model_names(msg))
        m = (msg or "").lower()
        cur = job_service.get_job(job_id, user_id=user_id)
        pct = cur.progress_pct if cur else 0
        if "pass1" in m or "loudnorm" in m:
            pct = max(pct, 40)
        elif "running ffmpeg" in m:
            pct = max(pct, 60)
        job_service.update_progress(job_id, pct=pct, msg=msg)

    try:
        result = run_normalize(
            input_path=input_path,
            output_path=out_path,
            settings=ns,
            log=_on_log_norm,
        )
    except Exception as exc:
        err = f"normalize crashed: {exc}\n{traceback.format_exc()[:1000]}"
        job_service.append_event(job_id, err, level="error")
        job_service.fail_job(job_id, error=err)
        return
    if not result.get("ok"):
        err = (result.get("error") or "ffmpeg failed")[:1000]
        job_service.append_event(job_id, f"Normalize failed: {err}", level="error")
        job_service.fail_job(job_id, error=err)
        return
    outputs = [str(out_path)]
    try:
        sidecar = out_path.with_suffix(".normalized.json")
        sidecar.write_text(
            json.dumps({
                "settings": ns.to_dict(),
                "measurements": result.get("measurements", {}),
                "size_in_bytes": result.get("size_in_bytes", 0),
                "size_out_bytes": result.get("size_out_bytes", 0),
                "duration_sec": result.get("duration_sec", 0),
            }, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        outputs.append(str(sidecar))
    except Exception:
        pass
    job_service.complete_job(
        job_id, output_paths=outputs, output_zip_path="",
        total_output_bytes=int(result.get("size_out_bytes", 0) or 0),
    )
    job_service.update_progress(job_id, pct=100, msg="Normalize done")
