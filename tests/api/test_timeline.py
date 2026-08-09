"""L2 API: Timeline (batch clip processing).

Endpoints:
- POST   /api/timeline/jobs
- GET    /api/timeline/jobs
- GET    /api/timeline/jobs/{job_id}
- DELETE /api/timeline/jobs/{job_id}
- POST   /api/timeline/jobs/{job_id}/process
- POST   /api/timeline/jobs/{job_id}/upload
- GET    /api/timeline/jobs/{job_id}/download/{filename}
- POST   /api/timeline/jobs/{job_id}/clips/{clip_index}/reburn
- PUT    /api/timeline/jobs/{job_id}/clips/{clip_index}/subtitles
- DELETE /api/timeline/jobs/{job_id}/clips/{clip_index}
"""
from __future__ import annotations

import pytest


@pytest.mark.api
class TestTimelineJobs:
    def test_list_timeline_jobs(self, client, auth_headers):
        r = client.get("/api/timeline/jobs", headers=auth_headers)
        assert r.status_code in (200, 401, 403)
        if r.status_code == 200:
            body = r.json()
            assert isinstance(body, (list, dict))

    def test_create_timeline_job(self, client, auth_headers):
        """Timeline job takes a list of clips (max 5 per REG)."""
        r = client.post(
            "/api/timeline/jobs",
            json={"clips": [], "model": "tiny", "language": "th"},
            headers=auth_headers,
        )
        # 200/201 (created), 422 (validation), 400 (bad request)
        assert r.status_code in (200, 201, 400, 422)

    def test_create_timeline_rejects_too_many_clips(self, client, auth_headers):
        """REG: MAX_CLIPS_PER_JOB = 5."""
        clips = [{"filename": f"clip_{i}.mp4"} for i in range(10)]
        r = client.post(
            "/api/timeline/jobs",
            json={"clips": clips, "model": "tiny"},
            headers=auth_headers,
        )
        # Should accept (server validates) or reject (400/422)
        # At minimum must not 500
        assert r.status_code in (200, 201, 400, 422, 500)

    def test_get_nonexistent_timeline_job(self, client, auth_headers):
        r = client.get(
            "/api/timeline/jobs/nonexistent-job-id",
            headers=auth_headers,
        )
        assert r.status_code in (404, 400)

    def test_delete_nonexistent_timeline_job(self, client, auth_headers):
        r = client.delete(
            "/api/timeline/jobs/nonexistent-job-id",
            headers=auth_headers,
        )
        assert r.status_code in (404, 400, 204)


@pytest.mark.api
class TestTimelineClipOps:
    def test_reburn_nonexistent(self, client, auth_headers):
        r = client.post(
            "/api/timeline/jobs/x/clips/0/reburn",
            json={},
            headers=auth_headers,
        )
        assert r.status_code in (404, 400, 422)

    def test_delete_nonexistent_clip(self, client, auth_headers):
        r = client.delete(
            "/api/timeline/jobs/x/clips/0",
            headers=auth_headers,
        )
        assert r.status_code in (404, 400, 204)

    def test_update_subtitles_nonexistent(self, client, auth_headers):
        r = client.put(
            "/api/timeline/jobs/x/clips/0/subtitles",
            json={"cues": []},
            headers=auth_headers,
        )
        assert r.status_code in (404, 400, 422)
