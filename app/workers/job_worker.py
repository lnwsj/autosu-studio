"""
Job worker — background thread that processes pending autosu_only jobs.

Lifecycle:
  - Started by app.main lifespan on app startup
  - Polls DB for pending jobs every worker_poll_interval seconds
  - For each pending job, claims it, runs the autosu engine, updates status
  - Stops cleanly on app shutdown (drains current job, then exits)

Why thread (not asyncio task)?
  - The autosu engine is CPU/IO bound (audio engine + ffmpeg) and synchronous.
  - Single thread keeps SQLite writes serialised (no lock contention).
  - We can raise worker_max_concurrency later if needed (worker pool).
"""
from __future__ import annotations

import logging
import os
import threading
import time
import traceback
from pathlib import Path
from typing import Any

from ..config import OUTPUT_DIR, settings
from ..db import get_connection
from ..services import job_service


logger = logging.getLogger("autosu.worker")


class JobWorker(threading.Thread):
    """Picks pending jobs and runs the autosu engine on them."""

    def __init__(self, *, poll_interval: float | None = None):
        super().__init__(name="autosu-job-worker", daemon=True)
        self.poll_interval = poll_interval or settings.worker_poll_interval
        self._stop_event = threading.Event()
        self._current_job_id: str | None = None
        self.heartbeat_path = settings.db_path.parent / "worker_heartbeat.json"

    # ---- Lifecycle ----
    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        logger.info("JobWorker started (poll=%.1fs)", self.poll_interval)
        while not self._stop_event.is_set():
            try:
                self._write_heartbeat("running")
                self._tick()
            except Exception as exc:
                logger.exception("Worker tick failed: %s", exc)
            # Sleep, but wake up promptly on stop
            self._stop_event.wait(timeout=self.poll_interval)
        self._write_heartbeat("stopped")
        logger.info("JobWorker stopped")

    def _write_heartbeat(self, status: str) -> None:
        try:
            import json
            self.heartbeat_path.parent.mkdir(parents=True, exist_ok=True)
            self.heartbeat_path.write_text(
                json.dumps(
                    {
                        "worker_id": "main",
                        "status": status,
                        "ts": time.time(),
                        "current_job": self._current_job_id,
                    }
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    # ---- Main loop body ----
    def _tick(self) -> None:
        job_row = job_service.claim_pending_job()
        if not job_row:
            return
        self._current_job_id = str(job_row["id"])

        # ---- Pre-job guards: ensure clean slate (kill strays, log mem) ----
        try:
            self._kill_stray_ffmpeg(self._current_job_id)
        except Exception:
            pass
        try:
            from ..core.autosu_engine import get_memory_stats, _format_mem
            mem = get_memory_stats()
            job_service.append_event(
                self._current_job_id, f"[mem] pre-job {_format_mem(mem)}", level="info"
            )
        except Exception:
            pass

        try:
            self._process(job_row)
        except Exception as exc:
            err = f"unhandled: {exc}\n{traceback.format_exc()[:1000]}"
            logger.exception("Job %s failed: %s", self._current_job_id, exc)
            try:
                job_service.fail_job(self._current_job_id, error=err)
            except Exception:
                pass
        finally:
            # ---- Post-job cleanup: ALWAYS run ----
            try:
                self._kill_stray_ffmpeg(self._current_job_id)
            except Exception:
                pass
            try:
                from ..core.autosu_engine import autosu_release_all, get_memory_stats, _format_mem
                summary = autosu_release_all()
                mem = get_memory_stats()
                job_service.append_event(
                    self._current_job_id,
                    f"[mem] post-job cleanup engine_unloaded={summary.get('whisper_released', 0)} "
                    f"cached={summary.get('remaining_cached', 0)} {_format_mem(mem)}",
                    level="info",
                )
            except Exception as exc:
                logger.warning("post-job cleanup error: %s", exc)
            self._current_job_id = None
            self._write_heartbeat("running")

    @staticmethod
    def _kill_stray_ffmpeg(job_id: str | None = None) -> int:
        """Kill orphan ffmpeg processes (defensive — prevents RAM creep).

        Safety: only kill ffmpegs whose parent is NOT our process (or 1/init).
        This protects whisper's internal ffmpeg call which is our own child.
        Returns count of killed processes.
        """
        import os as _os
        import signal as _sig
        if _os.name == "nt":
            return 0  # handled differently on Windows
        my_pid = _os.getpid()
        killed = 0
        try:
            import subprocess as _sp
            # Find all ffmpeg processes
            ps = _sp.run(
                ["ps", "-eo", "pid,ppid,comm,args"],
                capture_output=True, text=True, timeout=5,
            )
            if ps.returncode != 0:
                return 0
            for line in ps.stdout.splitlines()[1:]:
                parts = line.split(None, 3)
                if len(parts) < 4:
                    continue
                pid_s, ppid_s, comm = parts[0], parts[1], parts[2]
                args = parts[3] if len(parts) > 3 else ""
                if "ffmpeg" not in comm and "ffmpeg" not in args:
                    continue
                try:
                    pid = int(pid_s)
                    ppid = int(ppid_s)
                except ValueError:
                    continue
                if pid == my_pid:
                    continue
                # Skip if parent is us (our own subprocess — whisper's ffmpeg)
                if ppid == my_pid:
                    continue
                # Skip if parent is PID 1 (might be a daemon we want to keep)
                # but those are usually our orphans, so kill them
                try:
                    _os.killpg(pid, _sig.SIGKILL)
                    killed += 1
                except (ProcessLookupError, PermissionError):
                    pass
        except Exception:
            pass
        if killed and job_id:
            try:
                job_service.append_event(
                    job_id, f"[cleanup] killed {killed} stray ffmpeg process(es)", level="info"
                )
            except Exception:
                pass
        return killed

    def _process(self, job_row: dict) -> None:
        """Run the autosu engine on a claimed job."""
        from dataclasses import asdict
        from ..core.autosu_engine import run_autosu_on_outputs
        from ..core.autosu_settings import load_autosu_settings

        job_id = str(job_row["id"])
        user_id = int(job_row["user_id"])
        input_path = str(job_row["input_path"])
        input_filename = str(job_row.get("input_filename", ""))
        job_mode = str(job_row.get("mode", "autosu_only"))

        # ---- Normalize-only job path ----
        if job_mode == "normalize_only":
            from ..core.normalize_engine import run_normalize
            from ..core.normalize_settings import NormalizeSettings
            # Read settings from job_row directly (overrides not parsed yet)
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
                job_service.append_event(job_id, msg)
                m = (msg or "").lower()
                cur = job_service.get_job(job_id, user_id=user_id)
                pct = cur.progress_pct if cur else 0
                if "pass1" in m or "loudnorm" in m:
                    pct = max(pct, 40)
                elif "running ffmpeg" in m:
                    pct = max(pct, 60)
                elif "ffmpeg failed" in m:
                    pct = pct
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
                # sidecar JSON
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
                job_id,
                output_paths=outputs,
                output_zip_path="",
                total_outputs=len(outputs),
                total_output_bytes=int(result.get("size_out_bytes", 0) or 0),
            )
            job_service.update_progress(job_id, pct=100, msg="Normalize done")
            return

        # settings override
        try:
            import json
            overrides = json.loads(str(job_row.get("settings_json", "{}")))
        except Exception:
            overrides = {}
        # Load global settings, then layer job-level overrides
        base = load_autosu_settings()
        # AutoSuSettings uses slots=True — use dataclasses.asdict instead of __dict__
        merged_kwargs = asdict(base)
        for k, v in (overrides or {}).items():
            if k in merged_kwargs:
                merged_kwargs[k] = v
        try:
            from ..core.autosu_settings import AutoSuSettings as _ASS

            job_settings = _ASS(**merged_kwargs)
        except Exception as exc:
            err = f"invalid settings override: {exc}"
            job_service.append_event(job_id, err, level="error")
            job_service.fail_job(job_id, error=err)
            return
        # Output dir per-job
        out_dir = OUTPUT_DIR / str(user_id) / job_id
        out_dir.mkdir(parents=True, exist_ok=True)
        log = lambda m: None  # placeholder; real log below
        # Run engine
        job_service.append_event(job_id, f"Engine start: {input_filename}")
        job_service.update_progress(job_id, pct=1, msg="Starting engine")
        cancelled = {"flag": False}

        def _on_log(msg: str) -> None:
            job_service.append_event(job_id, msg)
            # crude progress mapping from log keywords
            m = (msg or "").lower()
            pct = job_service.get_job(job_id, user_id=user_id)
            cur = pct.progress_pct if pct else 0
            if "transcrib" in m or "asr" in m:
                cur = max(cur, 30)
            elif "spellfix" in m:
                cur = max(cur, 60)
            elif "burn" in m or "encode" in m or "render" in m:
                cur = max(cur, 80)
            elif "done" in m or "completed" in m or "wrote" in m:
                cur = max(cur, 99)
            job_service.update_progress(job_id, pct=cur, msg=msg)

        def _is_cancelled() -> bool:
            if cancelled["flag"]:
                return True
            j = job_service.get_job(job_id, user_id=user_id)
            return bool(j and j.status == "cancelled")

        # Plumb the per-user AI polish API key into the engine via ContextVar.
        # This is thread-safe + async-safe — concurrent requests/jobs can't
        # observe each other's key. Replaces the previous os.environ mutation
        # which leaked the key across concurrent requests.
        from ..core.autosu_engine import _CURRENT_POLISH_KEY as _polish_key_var
        _injected_key = (getattr(job_settings, "audio_polish_api_key", "") or "").strip()
        _key_token = _polish_key_var.set(_injected_key) if _injected_key else None

        try:
            result = run_autosu_on_outputs(
                [input_path],
                job_settings,
                output_root=out_dir,
                log_cb=_on_log,
                cancel_check=_is_cancelled,
            )
        except Exception as exc:
            err = f"engine crashed: {exc}\n{traceback.format_exc()[:1000]}"
            job_service.append_event(job_id, err, level="error")
            job_service.fail_job(job_id, error=err)
            return
        finally:
            if _key_token is not None:
                _polish_key_var.reset(_key_token)
        if _is_cancelled():
            # clean partial outputs
            for p in (result.get("outputs") or []):
                try:
                    Path(str(p)).unlink(missing_ok=True)
                except Exception:
                    pass
            return
        outputs = [str(p) for p in (result.get("outputs") or []) if str(p or "").strip()]
        errors = [str(e) for e in (result.get("errors") or []) if str(e).strip()]
        if not outputs:
            err = errors[0] if errors else "no output produced (engine returned 0 files)"
            job_service.fail_job(job_id, error=err)
            return
        total_bytes = 0
        for p in outputs:
            try:
                total_bytes += Path(p).stat().st_size
            except Exception:
                pass
        job_service.complete_job(
            job_id,
            output_paths=outputs,
            total_output_bytes=total_bytes,
        )
        job_service.append_event(
            job_id, f"Done: {len(outputs)} file(s), {total_bytes} bytes"
        )

    # ---- Health helpers (read by /healthz) ----
    @staticmethod
    def read_heartbeat(heartbeat_path: Path) -> dict | None:
        try:
            import json
            return json.loads(heartbeat_path.read_text(encoding="utf-8"))
        except Exception:
            return None


# ---------------------------------------------------------------------------
# Stale-job recovery (called once on startup)
# ---------------------------------------------------------------------------
def recover_stale_jobs(stale_minutes: int = 30) -> list[str]:
    """Mark stale 'running' jobs as 'error' so the worker can pick them up cleanly.

    A job is considered stale only when ALL of:
      - status = 'running'
      - started_at is set (the old OR started_at='' branch was a no-op
        because every job gets started_at set when claimed)
      - started_at < cutoff (worker hasn't heartbeat'd in stale_minutes)
      - finished_at is empty (defensive — finished jobs shouldn't be running)
    """
    from datetime import datetime, timedelta, timezone

    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=stale_minutes)).isoformat()
    conn = get_connection()
    rows = conn.execute(
        "SELECT id FROM jobs WHERE status = 'running' "
        "AND started_at != '' AND started_at IS NOT NULL "
        "AND started_at < ? "
        "AND (finished_at = '' OR finished_at IS NULL)",
        (cutoff,),
    ).fetchall()
    recovered: list[str] = []
    for r in rows:
        job_id = str(r["id"])
        try:
            job_service.fail_job(
                job_id, error=f"Recovered: stale 'running' job (>{stale_minutes}min)"
            )
            recovered.append(job_id)
        except Exception:
            pass
    return recovered


__all__ = ["JobWorker", "recover_stale_jobs"]
