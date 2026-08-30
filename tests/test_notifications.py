"""Notification API, terminal-job events, and browser-independent worker tests."""
from __future__ import annotations

import time


def _register(email: str) -> dict:
    from app.models.user import UserCreate
    from app.services.auth_service import register

    return register(
        UserCreate(email=email, password="StrongPass123!", display_name="Notification tester")
    )


def _job_for(user_id: int, filename: str = "thai-video.mp4"):
    from app.services.job_service import create_autosu_job

    return create_autosu_job(
        user_id=user_id,
        input_path=f"/isolated/uploads/{user_id}/{filename}",
        input_filename=filename,
        input_size=123,
        settings={"mode": "speed"},
    )


def test_schema_has_user_scoped_notification_indexes(fresh_db):
    from app import db as _db

    table = _db.get_connection().execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='notifications'"
    ).fetchone()
    assert table is not None
    indexes = {
        row["name"]
        for row in _db.get_connection().execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='notifications'"
        ).fetchall()
    }
    assert {"idx_notifications_user_read", "idx_notifications_user_id"} <= indexes


def test_done_job_creates_one_persistent_notification(fresh_db):
    from app.services import job_service, notification_service

    pair = _register("done-notification@example.com")
    job = _job_for(pair["user"]["id"])
    job_service.complete_job(job.id, output_paths=["/isolated/outputs/job.srt"], total_output_bytes=10)
    # A duplicate terminal callback must not duplicate the unread item.
    job_service.complete_job(job.id, output_paths=["/isolated/outputs/job.srt"], total_output_bytes=10)

    rows, unread = notification_service.list_notifications(user_id=pair["user"]["id"])
    assert unread == 1
    assert len(rows) == 1
    assert rows[0]["kind"] == "job_done"
    assert rows[0]["job_id"] == job.id
    assert rows[0]["read_at"] == ""


def test_notification_api_is_scoped_and_can_mark_read(fresh_db):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services.notification_service import create_notification

    first = _register("first-notification@example.com")
    second = _register("second-notification@example.com")
    notification = create_notification(
        user_id=first["user"]["id"],
        kind="job_done",
        title="Ready",
        message="thai-video.mp4 is ready.",
        job_id="job-first",
    )

    client = TestClient(app)
    h1 = {"Authorization": f"Bearer {first['access_token']}"}
    h2 = {"Authorization": f"Bearer {second['access_token']}"}
    listed = client.get("/api/notifications", headers=h1)
    assert listed.status_code == 200
    assert listed.json()["unread_count"] == 1
    assert listed.json()["notifications"][0]["id"] == notification["id"]
    assert client.get("/api/notifications", headers=h2).json()["notifications"] == []

    marked = client.patch(f"/api/notifications/{notification['id']}/read", headers=h1)
    assert marked.status_code == 200
    assert marked.json()["notification"]["read_at"]
    assert client.get("/api/notifications?unread_only=true", headers=h1).json()["unread_count"] == 0


def test_public_gallery_handles_sqlite_rows(fresh_db):
    """The default landing page must not 500 while loading recent work."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services import job_service

    pair = _register("gallery-notification@example.com")
    job = _job_for(pair["user"]["id"], "gallery-subtitle.mp4")
    job_service.complete_job(job.id, output_paths=["/isolated/outputs/gallery.srt"])
    response = TestClient(app).get("/api/gallery/recent")
    assert response.status_code == 200
    assert response.json()["jobs"][0]["filename"] == "gallery-subtitle.mp4"


def test_refresh_endpoint_returns_rotated_refresh_token(fresh_db):
    from fastapi.testclient import TestClient
    from app.main import app

    pair = _register("refresh-notification@example.com")
    client = TestClient(app)
    response = client.post(
        "/api/auth/refresh", json={"refresh_token": pair["refresh_token"]}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["refresh_token"]
    assert body["refresh_token"] != pair["refresh_token"]
    assert body["refresh_expires_at"]
    assert client.post(
        "/api/auth/refresh", json={"refresh_token": pair["refresh_token"]}
    ).status_code == 401


def test_worker_finishes_queued_job_without_browser_connection(fresh_db, monkeypatch):
    """The server worker owns the queue; it does not depend on a browser tab."""
    from app.core import autosu_engine
    from app.services import job_service
    from app.workers.job_worker import JobWorker

    pair = _register("worker-notification@example.com")
    job = _job_for(pair["user"]["id"], "queued-after-close.mp4")

    # Keep this test focused on queue ownership, not model/FFmpeg availability.
    monkeypatch.setattr(autosu_engine, "get_memory_stats", lambda: {})
    monkeypatch.setattr(autosu_engine, "_format_mem", lambda _stats: "mem=test")
    monkeypatch.setattr(
        autosu_engine,
        "autosu_release_all",
        lambda: {"whisper_released": 0, "remaining_cached": 0},
    )

    def fake_process(self, row):
        job_service.complete_job(str(row["id"]), output_paths=["/isolated/outputs/queued.srt"])

    monkeypatch.setattr(JobWorker, "_process", fake_process)
    worker = JobWorker(poll_interval=0.01)
    assert worker.daemon is True
    worker.start()
    try:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            current = job_service.get_job(job.id, user_id=pair["user"]["id"])
            if current and current.status == "done":
                break
            time.sleep(0.02)
        current = job_service.get_job(job.id, user_id=pair["user"]["id"])
        assert current is not None
        assert current.status == "done"
    finally:
        worker.stop()
        worker.join(timeout=3)
    assert notification_service_count(pair["user"]["id"], job.id) == 1


def notification_service_count(user_id: int, job_id: str) -> int:
    from app.services.notification_service import list_notifications

    rows, _ = list_notifications(user_id=user_id)
    return sum(1 for row in rows if row["job_id"] == job_id)
