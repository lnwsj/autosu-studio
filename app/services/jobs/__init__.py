"""Job service — CRUD, lifecycle, and statistics.

Public API re-exported here for backward compatibility.

Modules:
- ``repository`` — DB CRUD: create, list, get, save_cues, get_srt_path, get_events
- ``lifecycle`` — worker-driven: claim, progress, complete, fail, cancel, delete, rerun
- ``queries``   — read-only stats: count_jobs, count_by_status, user/admin dashboard
"""
from .repository import (
    create_autosu_job,
    format_srt,
    get_cues,
    get_events,
    get_job,
    get_job_any,
    get_srt_path,
    list_jobs,
    parse_srt,
    save_cues,
)
from .lifecycle import (
    append_event,
    append_events_batch,
    bulk_delete_jobs,
    cancel_job,
    claim_pending_job,
    complete_job,
    delete_job,
    fail_job,
    rerun_job,
    update_progress,
)
from .queries import (
    admin_dashboard_stats,
    count_by_status,
    count_jobs,
    user_dashboard_stats,
)

__all__ = [
    # repository
    "create_autosu_job",
    "list_jobs",
    "get_job",
    "get_job_any",
    "get_cues",
    "parse_srt",
    "format_srt",
    "save_cues",
    "get_srt_path",
    "get_events",
    # lifecycle
    "claim_pending_job",
    "update_progress",
    "append_event",
    "append_events_batch",
    "complete_job",
    "fail_job",
    "cancel_job",
    "delete_job",
    "bulk_delete_jobs",
    "rerun_job",
    # queries
    "count_jobs",
    "count_by_status",
    "user_dashboard_stats",
    "admin_dashboard_stats",
]
