"""Timeline Studio Pydantic models."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

TimelineJobStatus = Literal["created", "processing", "done", "error", "cancelled"]
TimelineClipStatus = Literal["pending", "uploaded", "processing", "done", "error"]


class TimelineJobCreate(BaseModel):
    settings: dict = Field(default_factory=dict)


class TimelineSubtitleUpdate(BaseModel):
    """Update subtitles for a clip — cues are list of [start, end, text]."""
    cues: list[list] = Field(default_factory=list)
    """Each cue is [start_seconds, end_seconds, text]"""


class TimelineClipOut(BaseModel):
    id: str
    job_id: str
    clip_index: int
    filename: str = ""
    file_size: int = 0
    duration_sec: float = 0
    status: TimelineClipStatus = "pending"
    srt_path: str = ""
    ass_path: str = ""
    output_path: str = ""
    cues: list[list] = Field(default_factory=list)
    error: str = ""


class TimelineJobOut(BaseModel):
    id: str
    user_id: int
    status: TimelineJobStatus = "created"
    total_clips: int = 0
    processed_clips: int = 0
    settings: dict = Field(default_factory=dict)
    error: str = ""
    created_at: str = ""
    updated_at: str = ""
    started_at: str = ""
    finished_at: str = ""
    clips: list[TimelineClipOut] = Field(default_factory=list)


class TimelineExportRequest(BaseModel):
    """Request to export selected clips."""
    clip_indices: list[int] = Field(default_factory=list)
    """Empty = export all. Otherwise list of clip_index values."""
    include_original: bool = False
    """Also include the original video file (without burned subs)."""
