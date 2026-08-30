"""In-memory job store with WebSocket broadcaster."""
from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any, Callable, Awaitable


@dataclass
class Job:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    filename: str = ""
    state: str = "queued"
    progress: float = 0.0
    stage: str = ""
    message: str = ""
    has_audio: bool = False
    duration_sec: float = 0.0
    cue_count: int = 0
    cues: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    video_path: str = ""
    srt_path: str = ""
    output_path: str = ""
    log: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class JobsStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._listeners: dict[str, set[Callable[[dict[str, Any]], Awaitable[None]]]] = {}
        self._lock = asyncio.Lock()

    async def create(self, filename: str, video_path: str) -> Job:
        async with self._lock:
            job = Job(filename=filename, video_path=video_path)
            self._jobs[job.id] = job
            await self._broadcast(job)
            return job

    async def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    async def list(self) -> list[Job]:
        return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    async def update(self, job_id: str, **fields: Any) -> Job | None:
        async with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            for k, v in fields.items():
                setattr(job, k, v)
            job.updated_at = time.time()
            await self._broadcast(job)
            return job

    async def log_line(self, job_id: str, line: str) -> None:
        async with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job.log.append(line)
            if len(job.log) > 500:
                job.log = job.log[-500:]
            job.updated_at = time.time()
            await self._broadcast(job)

    async def subscribe(self, job_id: str, callback: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
        async with self._lock:
            self._listeners.setdefault(job_id, set()).add(callback)
            job = self._jobs.get(job_id)
            if job:
                try:
                    await callback(job.to_dict())
                except Exception:
                    pass

    async def unsubscribe(self, job_id: str, callback: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
        async with self._lock:
            if job_id in self._listeners:
                self._listeners[job_id].discard(callback)
                if not self._listeners[job_id]:
                    del self._listeners[job_id]

    async def _broadcast(self, job: Job) -> None:
        payload = job.to_dict()
        listeners = list(self._listeners.get(job.id, set()))
        for cb in listeners:
            try:
                await cb(payload)
            except Exception:
                pass

    async def delete(self, job_id: str) -> bool:
        async with self._lock:
            return self._jobs.pop(job_id, None) is not None
