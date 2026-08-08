"""Backward-compat shim — use ``app.workers`` instead."""
from .process import process_autosu_job, process_normalize_job
from .recovery import recover_stale_jobs
from .worker import JobWorker

__all__ = ["JobWorker", "recover_stale_jobs", "process_autosu_job", "process_normalize_job"]
