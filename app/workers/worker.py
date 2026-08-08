"""Job worker — main background thread that polls DB and runs jobs.

Lifecycle:
- Started by app.main lifespan on app startup
- Polls DB for pending jobs every worker_poll_interval seconds
- For each pending job, claims it, dispatches to process_autosu_job or
  process_normalize_job, updates status
- Stops cleanly on app shutdown

Why thread (not asyncio task)?
- The autosu engine is CPU/IO bound (Whisper, ffmpeg) and synchronous.
- Single thread keeps SQLite writes serialised (no lock contention).
"""
from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import threading
import time
import traceback
from pathlib import Path

from ..config import settings
from ..services import job_service
from .process import process_autosu_job, process_normalize_job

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
            self._stop_event.wait(timeout=self.poll_interval)
        self._write_heartbeat("stopped")
        logger.info("JobWorker stopped")

    def _write_heartbeat(self, status: str) -> None:
        try:
            self.heartbeat_path.parent.mkdir(parents=True, exist_ok=True)
            self.heartbeat_path.write_text(
                json.dumps({
                    "worker_id": "main",
                    "status": status,
                    "ts": time.time(),
                    "current_job": self._current_job_id,
                }),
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
            self._dispatch(job_row)
        except Exception as exc:
            err = f"unhandled: {exc}\n{traceback.format_exc()[:1000]}"
            logger.exception("Job %s failed: %s", self._current_job_id, exc)
            try:
                job_service.fail_job(self._current_job_id, error=err)
            except Exception:
                pass
        finally:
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
                    f"[mem] post-job cleanup AI={summary.get('whisper_released', 0)} "
                    f"cached={summary.get('remaining_cached', 0)} {_format_mem(mem)}",
                    level="info",
                )
            except Exception as exc:
                logger.warning("post-job cleanup error: %s", exc)
            self._current_job_id = None
            self._write_heartbeat("running")

    def _dispatch(self, job_row: dict) -> None:
        """Route to the right processor based on job mode."""
        mode = str(job_row.get("mode", "autosu_only"))
        if mode == "normalize_only":
            process_normalize_job(job_row)
        else:
            process_autosu_job(job_row)

    # ---- Stray ffmpeg cleanup ----
    @staticmethod
    def _kill_stray_ffmpeg(job_id: str | None = None) -> int:
        """Kill orphan ffmpeg processes (defensive — prevents RAM creep).

        Safety: only kill ffmpegs whose parent is NOT our process.
        This protects whisper's internal ffmpeg call which is our own child.
        Returns count of killed processes.
        """
        if os.name == "nt":
            return 0
        my_pid = os.getpid()
        killed = 0
        try:
            ps = subprocess.run(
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
                if ppid == my_pid:
                    continue
                try:
                    os.killpg(pid, signal.SIGKILL)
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

    # ---- Health helpers (read by /healthz) ----
    @staticmethod
    def read_heartbeat(heartbeat_path: Path) -> dict | None:
        try:
            return json.loads(heartbeat_path.read_text(encoding="utf-8"))
        except Exception:
            return None
