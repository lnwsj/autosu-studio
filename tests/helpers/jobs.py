"""Job creation + wait helpers for L2/L3 tests.

REG-5: JobOut is Pydantic BaseModel — use getattr, not .get
REG-6: MySQL column is `output_zip_path` not `total_zip_path`
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import httpx


def create_job(
    client: httpx.Client,
    token: str,
    *,
    video_path: Optional[Path] = None,
    model: str = "tiny",  # fastest, for tests
    template: str = "yellow_pop",
    mode: str = "default",
) -> dict:
    """Create a job (and optionally upload a video).

    Returns the created job dict.
    """
    headers = {"Authorization": f"Bearer {token}"}

    # Step 1: create job
    r = client.post(
        "/api/jobs",
        json={
            "model": model,
            "template": template,
            "mode": mode,
            "language": "th",
        },
        headers=headers,
    )
    r.raise_for_status()
    job = r.json()
    job_id = job["id"]

    # Step 2: upload video if provided
    if video_path is not None:
        with open(video_path, "rb") as f:
            r = client.post(
                f"/api/jobs/{job_id}/upload",
                files={"file": (video_path.name, f, "video/mp4")},
                headers=headers,
            )
        r.raise_for_status()

    return job


def get_job(client: httpx.Client, token: str, job_id: str) -> dict:
    """Fetch a single job by ID."""
    r = client.get(f"/api/jobs/{job_id}", headers={"Authorization": f"Bearer {token}"})
    r.raise_for_status()
    return r.json()


def wait_for_status(
    client: httpx.Client,
    token: str,
    job_id: str,
    target_status: str,
    timeout: int = 300,
    poll_interval: float = 2.0,
) -> dict:
    """Poll a job until it reaches target_status or timeout.

    target_status: one of 'pending', 'processing', 'done', 'error', 'cancelled'
    """
    deadline = time.time() + timeout
    headers = {"Authorization": f"Bearer {token}"}
    last_status = None
    while time.time() < deadline:
        r = client.get(f"/api/jobs/{job_id}", headers=headers)
        r.raise_for_status()
        job = r.json()
        last_status = job.get("status")
        if last_status == target_status:
            return job
        if last_status == "error":
            raise AssertionError(
                f"Job {job_id} errored: {job.get('error_msg') or job.get('last_error') or 'unknown'}"
            )
        time.sleep(poll_interval)
    raise TimeoutError(
        f"Job {job_id} did not reach '{target_status}' in {timeout}s "
        f"(last status: {last_status})"
    )


def clone_job(client: httpx.Client, token: str, source_job_id: str) -> dict:
    """Clone a job — A8 clone button flow.

    The frontend calls /api/jobs/{id} then saves to draft, but this helper
    does it via the API directly.
    """
    headers = {"Authorization": f"Bearer {token}"}
    r = client.get(f"/api/jobs/{source_job_id}", headers=headers)
    r.raise_for_status()
    source = r.json()
    # Build new job with same settings
    r = client.post(
        "/api/jobs",
        json={
            "model": source.get("model", "tiny"),
            "template": source.get("template", "yellow_pop"),
            "mode": source.get("mode", "default"),
            "language": source.get("language", "th"),
        },
        headers=headers,
    )
    r.raise_for_status()
    return r.json()


def retry_phase(
    client: httpx.Client, token: str, job_id: str, phase: str
) -> dict:
    """Retry a specific phase (transcribe / burn / all)."""
    r = client.post(
        f"/api/jobs/{job_id}/retry-phase",
        json={"phase": phase},
        headers={"Authorization": f"Bearer {token}"},
    )
    r.raise_for_status()
    return r.json()
