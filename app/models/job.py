"""Job-related Pydantic models."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


JobStatus = Literal["pending", "running", "done", "error", "cancelled"]


class JobOut(BaseModel):
    id: str
    user_id: int
    mode: str
    status: JobStatus
    input_path: str = ""
    input_filename: str
    input_size: int
    progress_pct: int
    progress_msg: str
    error: str
    output_paths: list[str] = Field(default_factory=list)
    total_zip_path: str = ""
    total_outputs: int
    total_output_bytes: int
    settings: dict = Field(default_factory=dict)
    created_at: str
    started_at: str
    finished_at: str
    batch_id: str = ""


class JobListResponse(BaseModel):
    jobs: list[JobOut]
    total: int


class JobCreateResponse(BaseModel):
    job: JobOut
    message: str = "Job queued for processing"


class JobDeleteResponse(BaseModel):
    ok: bool
    deleted: bool
    cancelled: bool
    message: str


class JobEventOut(BaseModel):
    id: int
    ts: str
    level: str
    message: str


class JobEventsResponse(BaseModel):
    job_id: str
    events: list[JobEventOut]
