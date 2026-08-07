"""Job-related Pydantic schemas."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


JobMode = Literal["autosu_only", "normalize_only"]
JobStatusStr = Literal["pending", "running", "done", "error", "cancelled"]


class JobStatus(BaseModel):
    """Standalone status payload (lightweight)."""
    status: JobStatusStr
    progress_pct: int = 0
    progress_msg: str = ""


class JobOut(BaseModel):
    """The main job representation returned by the API."""
    id: str
    user_id: int
    mode: JobMode = "autosu_only"
    status: JobStatusStr = "pending"
    input_path: str = ""
    input_filename: str = ""
    input_size: int = 0
    progress_pct: int = 0
    progress_msg: str = ""
    error: str = ""
    output_paths: list[str] = Field(default_factory=list)
    total_outputs: int = 0
    total_output_bytes: int = 0
    settings: dict = Field(default_factory=dict)
    created_at: str = ""
    started_at: str = ""
    finished_at: str = ""


class JobCreateResponse(BaseModel):
    job: JobOut
    message: str = ""


class JobDeleteResponse(BaseModel):
    ok: bool
    deleted: int = 0
    cancelled: int = 0
    message: str = ""


class JobEvent(BaseModel):
    id: int
    ts: str
    level: str = "info"
    message: str


class JobEventsResponse(BaseModel):
    job_id: str
    events: list[JobEvent]


class JobListResponse(BaseModel):
    jobs: list[JobOut]
    total: int = 0


__all__ = [
    "JobMode",
    "JobStatusStr",
    "JobStatus",
    "JobOut",
    "JobCreateResponse",
    "JobDeleteResponse",
    "JobEvent",
    "JobEventsResponse",
    "JobListResponse",
]
