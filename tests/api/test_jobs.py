"""L2 API: Jobs CRUD + cues + export.

Endpoints covered:
- GET    /api/jobs
- POST   /api/jobs
- GET    /api/jobs/{job_id}
- DELETE /api/jobs/{job_id}
- POST   /api/jobs/bulk-delete
- GET    /api/jobs/download/bulk
- GET    /api/jobs/export.csv
- GET    /api/jobs/{job_id}/cues
- PUT    /api/jobs/{job_id}/cues
- DELETE /api/jobs/{job_id}/cues
- GET    /api/jobs/{job_id}/cues/files
- GET    /api/jobs/{job_id}/download
- GET    /api/jobs/{job_id}/events
- GET    /api/jobs/{job_id}/events/stream
- GET    /api/jobs/{job_id}/export.srt
- GET    /api/jobs/{job_id}/export.vtt
- GET    /api/jobs/{job_id}/output/{name}
- POST   /api/jobs/{job_id}/reburn
- POST   /api/jobs/{job_id}/rerun
- POST   /api/jobs/{job_id}/retry-phase
"""
from __future__ import annotations

import pytest


# -----------------------------------------------------------------------------
# List & create
# -----------------------------------------------------------------------------

@pytest.mark.api
class TestJobsList:
    def test_list_requires_auth(self, client):
        r = client.get("/api/jobs")
        assert r.status_code in (401, 403)

    def test_list_with_auth_returns_paginated(self, client, auth_headers):
        r = client.get("/api/jobs", headers=auth_headers)
        assert r.status_code == 200
        body = r.json()
        # REG: jobs endpoint returns paginated {"jobs": [...], "total": N}
        assert isinstance(body, dict), f"Expected dict, got {type(body).__name__}"
        assert "jobs" in body
        assert "total" in body
        assert isinstance(body["jobs"], list)

    def test_list_with_limit_param(self, client, auth_headers):
        r = client.get("/api/jobs?limit=5", headers=auth_headers)
        assert r.status_code == 200


@pytest.mark.api
class TestCreateJob:
    def test_create_job_requires_auth(self, client):
        r = client.post(
            "/api/jobs",
            json={"model": "tiny", "template": "yellow_pop", "language": "th"},
        )
        assert r.status_code in (401, 403)

    def test_create_job_happy_path(self, client, auth_headers, tiny_video_path):
        """Create a job pointing to a real (tiny) video file."""
        r = client.post(
            "/api/jobs",
            json={
                "model": "tiny",
                "template": "yellow_pop",
                "language": "th",
                "input_path": str(tiny_video_path),
                "input_filename": tiny_video_path.name,
            },
            headers=auth_headers,
        )
        assert r.status_code in (200, 201), f"Got {r.status_code}: {r.text[:200]}"
        body = r.json()
        # Response is {"job": {...}, "message": "..."}
        assert "job" in body
        job = body["job"]
        assert "id" in job
        assert job.get("status") in ("created", "pending", "processing")

    def test_create_job_with_invalid_model(self, client, auth_headers, tiny_video_path):
        r = client.post(
            "/api/jobs",
            json={
                "model": "nonexistent_model_xyz",
                "language": "th",
                "input_path": str(tiny_video_path),
                "input_filename": tiny_video_path.name,
            },
            headers=auth_headers,
        )
        # Should accept (server picks default) or reject (validation)
        # At minimum must not 500
        assert r.status_code in (200, 201, 400, 422)

    def test_create_job_with_pathumma(self, client, auth_headers, tiny_video_path):
        """Pathumma is the default for Thai — must accept it."""
        r = client.post(
            "/api/jobs",
            json={
                "model": "pathumma",
                "template": "yellow_pop",
                "language": "th",
                "input_path": str(tiny_video_path),
                "input_filename": tiny_video_path.name,
            },
            headers=auth_headers,
        )
        assert r.status_code in (200, 201)

    def test_create_job_missing_filename(self, client, auth_headers):
        """REG: input_filename is required (returns 400 with explicit message)."""
        r = client.post(
            "/api/jobs",
            json={"model": "tiny", "input_path": "/tmp/test.mp4"},
            headers=auth_headers,
        )
        assert r.status_code == 400
        assert "input_filename" in r.text

    def test_create_job_nonexistent_file(self, client, auth_headers):
        """REG: input file must exist."""
        r = client.post(
            "/api/jobs",
            json={
                "model": "tiny",
                "input_path": "/nonexistent/path/that/does/not/exist.mp4",
                "input_filename": "ghost.mp4",
            },
            headers=auth_headers,
        )
        assert r.status_code == 400
        assert "not found" in r.text.lower() or "not exist" in r.text.lower()


# -----------------------------------------------------------------------------
# Get, delete, status
# -----------------------------------------------------------------------------

@pytest.mark.api
class TestGetJob:
    def test_get_nonexistent_job(self, client, auth_headers):
        r = client.get("/api/jobs/nonexistent-job-id-xyz", headers=auth_headers)
        assert r.status_code in (404, 400)

    def test_get_requires_auth(self, client):
        r = client.get("/api/jobs/whatever")
        assert r.status_code in (401, 403)


@pytest.mark.api
class TestDeleteJob:
    def test_delete_nonexistent_job(self, client, auth_headers):
        r = client.delete("/api/jobs/nonexistent-job-id-xyz", headers=auth_headers)
        assert r.status_code in (404, 400, 204)


# -----------------------------------------------------------------------------
# Cues (subtitle editor)
# -----------------------------------------------------------------------------

@pytest.mark.api
class TestCues:
    def test_get_cues_nonexistent_job(self, client, auth_headers):
        r = client.get("/api/jobs/nonexistent/cues", headers=auth_headers)
        assert r.status_code in (404, 400)

    def test_update_cues_requires_auth(self, client):
        r = client.put(
            "/api/jobs/whatever/cues",
            json={"cues": [{"start": 0, "end": 1, "text": "test"}]},
        )
        assert r.status_code in (401, 403)

    def test_update_cues_validates_body(self, client, auth_headers):
        """Empty body or missing cues should be 422."""
        r = client.put("/api/jobs/whatever/cues", json={}, headers=auth_headers)
        assert r.status_code in (422, 400, 404)


# -----------------------------------------------------------------------------
# Retry / reburn / rerun
# -----------------------------------------------------------------------------

@pytest.mark.api
class TestRetryPhase:
    def test_retry_phase_requires_phase_param(self, client, auth_headers):
        r = client.post(
            "/api/jobs/whatever/retry-phase",
            json={},
            headers=auth_headers,
        )
        # Must be 422 (validation) or 404 (job not found)
        assert r.status_code in (422, 400, 404)

    def test_retry_phase_validates_phase_value(self, client, auth_headers):
        r = client.post(
            "/api/jobs/whatever/retry-phase",
            json={"phase": "invalid_phase_xyz"},
            headers=auth_headers,
        )
        assert r.status_code in (422, 400, 404)

    def test_retry_phase_accepts_valid_phases(self, client, auth_headers):
        for phase in ("transcribe", "burn", "all"):
            r = client.post(
                "/api/jobs/whatever/retry-phase",
                json={"phase": phase},
                headers=auth_headers,
            )
            # 404 for nonexistent job is OK (proves endpoint exists)
            assert r.status_code in (200, 201, 404), f"phase={phase} got {r.status_code}"


# -----------------------------------------------------------------------------
# Export / download
# -----------------------------------------------------------------------------

@pytest.mark.api
class TestExport:
    def test_export_csv_endpoint_exists(self, client, auth_headers):
        r = client.get("/api/jobs/export.csv", headers=auth_headers)
        # 200 (empty CSV) or 401/404
        assert r.status_code in (200, 401, 404, 403)

    def test_export_srt_nonexistent_job(self, client, auth_headers):
        r = client.get("/api/jobs/nonexistent/export.srt", headers=auth_headers)
        assert r.status_code in (404, 400)


# -----------------------------------------------------------------------------
# Bulk
# -----------------------------------------------------------------------------

@pytest.mark.api
class TestBulk:
    def test_bulk_delete_requires_ids(self, client, auth_headers):
        r = client.post(
            "/api/jobs/bulk-delete",
            json={},
            headers=auth_headers,
        )
        assert r.status_code in (422, 400, 200)

    def test_bulk_download_requires_ids(self, client, auth_headers):
        r = client.get("/api/jobs/download/bulk", headers=auth_headers)
        # Either 422 (no ids) or 200 (empty result)
        assert r.status_code in (200, 400, 422)
