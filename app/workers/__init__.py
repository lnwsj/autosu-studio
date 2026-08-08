"""Background workers — modules:
- ``log_buffer``  — module-level log buffer for batched DB writes
- ``process``     — process_autosu_job + process_normalize_job
- ``worker``      — JobWorker thread class
- ``recovery``    — recover_stale_jobs (startup hook)

Public API re-exported for backward compat.
"""
from .recovery import recover_stale_jobs
from .worker import JobWorker

__all__ = ["JobWorker", "recover_stale_jobs"]
