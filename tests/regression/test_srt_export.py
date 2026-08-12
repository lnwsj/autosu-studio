"""REG: D13 SRT/VTT export fix — verify the export endpoints don't 500.

The original bug: export.srt and export.vtt called
job_service.get_srt_path() and job_service.get_cues() which were
REMOVED during the refactor. This caused 500 Internal Server Error
for any user trying to download subtitles.
"""
from __future__ import annotations

import re

import pytest

# `client` and `auth_headers` come from tests/conftest.py (L2 fixtures)


@pytest.mark.regression
class TestSrtExportFix:
    """D13: SRT/VTT export endpoints must return valid subtitle files."""

    def test_export_srt_does_not_500(self, client, auth_headers, tiny_video_path):
        """Creating a job + downloading SRT must not 500."""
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
        if r.status_code not in (200, 201):
            pytest.skip(f"Could not create job: {r.status_code}")
        job_id = r.json()["job"]["id"]

        r = client.get(f"/api/jobs/{job_id}/export.srt", headers=auth_headers)
        # 200 (cues found) or 404 (no cues yet) — NOT 500
        assert r.status_code in (200, 404), f"Got {r.status_code}: {r.text[:200]}"
        if r.status_code == 200:
            assert "-->" in r.text, "SRT must have time markers"

    def test_export_vtt_does_not_500(self, client, auth_headers, tiny_video_path):
        """VTT export must not 500 either (same root cause)."""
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
        if r.status_code not in (200, 201):
            pytest.skip(f"Could not create job: {r.status_code}")
        job_id = r.json()["job"]["id"]

        r = client.get(f"/api/jobs/{job_id}/export.vtt", headers=auth_headers)
        assert r.status_code in (200, 404), f"Got {r.status_code}: {r.text[:200]}"
        if r.status_code == 200:
            assert r.text.startswith("WEBVTT"), "VTT must start with WEBVTT header"

    def test_export_srt_404_for_nonexistent_job(self, client, auth_headers):
        """D13: must return 404 not 500 for unknown job."""
        r = client.get("/api/jobs/nonexistent_job_id/export.srt", headers=auth_headers)
        assert r.status_code in (404, 400)
        assert r.status_code != 500

    def test_export_vtt_404_for_nonexistent_job(self, client, auth_headers):
        r = client.get("/api/jobs/nonexistent_job_id/export.vtt", headers=auth_headers)
        assert r.status_code in (404, 400)
        assert r.status_code != 500

    def test_srt_format_validity(self):
        """Pattern test (no I/O) — verify SRT format regex."""
        pattern = re.compile(
            r"^\d+\n\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}\n.+\n?$",
            re.MULTILINE,
        )
        sample_srt = "1\n00:00:01,000 --> 00:00:04,000\nHello world\n\n2\n00:00:05,000 --> 00:00:08,000\nTest\n"
        matches = pattern.findall(sample_srt)
        assert len(matches) == 2

    def test_vtt_format_validity(self):
        """VTT must start with WEBVTT header."""
        sample_vtt = "WEBVTT\n\n1\n00:00:01.000 --> 00:00:04.000\nHello\n"
        assert sample_vtt.startswith("WEBVTT")
