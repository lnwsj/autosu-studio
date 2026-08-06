"""Focused API contract tests for the production hardening work.

The module-level fixture redirects SQLite and upload/output storage to a
temporary directory before the full FastAPI application is imported.  This
keeps these integration tests away from the repository's real ``data/`` tree.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from _pytest.monkeypatch import MonkeyPatch


OLD_PASSWORD = "Correct-Old-Password-123!"
NEW_PASSWORD = "Correct-New-Password-456!"


@dataclass(frozen=True)
class Session:
    access_token: str
    refresh_token: str
    user_id: int
    email: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}


@pytest.fixture(scope="module")
def api_env(tmp_path_factory: pytest.TempPathFactory):
    """Run the real application against isolated SQLite and storage paths."""
    temp_root = tmp_path_factory.mktemp("api-contracts")
    upload_dir = temp_root / "uploads"
    output_dir = temp_root / "outputs"
    preview_dir = temp_root / "previews"
    for directory in (upload_dir, output_dir, preview_dir):
        directory.mkdir(parents=True, exist_ok=True)

    patcher = MonkeyPatch()
    from app import config, db

    # Close a connection that may have been created while pytest collected the
    # existing pure-function tests, then point every runtime consumer at temp.
    existing = getattr(db._local, "conn", None)
    if existing is not None:
        existing.close()
        delattr(db._local, "conn")

    patcher.setattr(config, "DATA_DIR", temp_root)
    patcher.setattr(config, "UPLOAD_DIR", upload_dir)
    patcher.setattr(config, "OUTPUT_DIR", output_dir)
    patcher.setattr(config, "PREVIEW_DIR", preview_dir)
    patcher.setattr(config, "DB_PATH", temp_root / "contracts.db")
    patcher.setattr(db, "DB_BACKEND", "sqlite")
    patcher.setattr(db, "DB_PATH", temp_root / "contracts.db")

    # Fast, deterministic test settings.  Assignment validation is not enabled
    # on the singleton, so a four-byte chunk is safe for these tiny fixtures.
    patcher.setattr(config.settings, "worker_enabled", False)
    patcher.setattr(config.settings, "guest_enabled", False)
    patcher.setattr(config.settings, "gallery_enabled", False)
    patcher.setattr(config.settings, "webhooks_enabled", False)
    patcher.setattr(config.settings, "upload_chunk_bytes", 4)
    patcher.setattr(config.settings, "upload_max_bytes", 1024)
    patcher.setattr(config.settings, "bcrypt_rounds", 4)
    patcher.setattr(config.settings, "auth_rate_limit_per_minute", 1000)
    patcher.setattr(config.settings, "api_rate_limit_per_minute", 10000)
    patcher.setattr(config.settings, "db_path", temp_root / "contracts.db")

    # Import after path patching so modules using ``from config import PATH``
    # capture only the isolated locations.
    from app import main as app_main
    from app.services import upload_service

    patcher.setattr(upload_service, "UPLOAD_DIR", upload_dir)
    app_main._rate_events.clear()
    db.init_schema()

    try:
        with TestClient(app_main.app, raise_server_exceptions=False) as client:
            yield SimpleNamespace(
                client=client,
                root=temp_root,
                upload_dir=upload_dir,
                db=db,
            )
    finally:
        connection = getattr(db._local, "conn", None)
        if connection is not None:
            connection.close()
            delattr(db._local, "conn")
        patcher.undo()


def _register(client: TestClient, *, password: str = OLD_PASSWORD) -> Session:
    # ``email-validator`` intentionally rejects the special-use ``.test`` TLD.
    # example.com is reserved for documentation and still passes syntax checks.
    email = f"contract-{uuid4().hex}@example.com"
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": "Contract Test"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return Session(
        access_token=body["access_token"],
        refresh_token=body["refresh_token"],
        user_id=int(body["user"]["id"]),
        email=email,
    )


def _completed_upload(
    client: TestClient,
    session: Session,
    *,
    content: bytes = b"abcdefghij",
    filename: str = "contract.mp4",
) -> dict:
    initialized = client.post(
        "/api/uploads/init",
        headers=session.headers,
        json={"filename": filename, "size": len(content)},
    )
    assert initialized.status_code == 200, initialized.text
    descriptor = initialized.json()
    chunk_size = int(descriptor["chunk_size"])
    for index, start in enumerate(range(0, len(content), chunk_size)):
        chunk = content[start : start + chunk_size]
        stored = client.post(
            f"/api/uploads/{descriptor['upload_id']}/chunk",
            params={"index": index},
            headers=session.headers,
            content=chunk,
        )
        assert stored.status_code == 200, stored.text
    completed = client.post(
        f"/api/uploads/{descriptor['upload_id']}/complete",
        headers=session.headers,
    )
    assert completed.status_code == 200, completed.text
    return completed.json()


def test_dashboard_recent_serializes_sqlite_rows_and_echoes_request_id(api_env) -> None:
    client = api_env.client
    session = _register(client)
    upload = _completed_upload(client, session, filename="dashboard.mp4")
    created = client.post(
        "/api/jobs",
        headers=session.headers,
        json={"upload_id": upload["upload_id"], "settings": {"model_name": "tiny"}},
    )
    assert created.status_code == 200, created.text

    request_id = f"dashboard-{uuid4()}"
    recent = client.get(
        "/api/dashboard/recent",
        headers={**session.headers, "X-Request-ID": request_id},
    )
    assert recent.status_code == 200, recent.text
    assert recent.headers["X-Request-ID"] == request_id
    assert recent.json()["jobs"][0]["filename"] == "dashboard.mp4"

    public_job = client.get(f"/api/jobs/{created.json()['job']['id']}", headers=session.headers)
    assert public_job.status_code == 200, public_job.text
    assert public_job.json()["settings"]["font_path"] == ""

    public_settings = client.get("/api/autosu/settings", headers=session.headers)
    assert public_settings.status_code == 200, public_settings.text
    assert public_settings.json()["settings"]["font_path"] == ""

    runtime = client.get("/api/autosu/runtime", headers=session.headers)
    assert runtime.status_code == 200, runtime.text
    assert "/" not in runtime.json()["ffmpeg_path"]
    assert "\\" not in runtime.json()["ffmpeg_path"]

    from app import config
    from app.services import job_service

    job_id = created.json()["job"]["id"]
    internal_path = api_env.upload_dir / str(session.user_id) / "private" / "dashboard.mp4"
    job_service.append_event(job_id, f"ffmpeg -i {internal_path}")
    events = client.get(f"/api/jobs/{job_id}/events", headers=session.headers)
    assert events.status_code == 200, events.text
    serialized = events.text
    assert str(api_env.root) not in serialized
    assert "<upload>" in serialized

    assert job_service.redact_runtime_paths(config.settings.whisper_models_dir) == "<model>"
    assert job_service.redact_runtime_paths(Path.home()) == "<home>"
    assert "/usr/bin/ffmpeg" not in job_service.redact_runtime_paths("failed at /usr/bin/ffmpeg")
    assert "C:\\temp\\private.log" not in job_service.redact_runtime_paths("failed at C:\\temp\\private.log")


def test_available_models_respect_operator_allowlist(api_env, monkeypatch) -> None:
    from app import config
    from app.services import model_service

    model_root = api_env.root / "models"
    model_root.mkdir(exist_ok=True)
    (model_root / "tiny.pt").write_bytes(b"tiny")
    (model_root / "small.pt").write_bytes(b"small")
    monkeypatch.setattr(config.settings, "whisper_models_dir", model_root)
    monkeypatch.setattr(config.settings, "pathumma_models_dir", api_env.root / "missing-pathumma")
    monkeypatch.setattr(config.settings, "subtitle_model_allowlist", "small")
    monkeypatch.setattr(model_service.importlib.util, "find_spec", lambda name: object())

    assert model_service.available_model_names() == ["small"]


def test_production_configuration_rejects_guest_mode() -> None:
    from app.config import Settings

    with pytest.raises(ValueError, match="guest, gallery, webhooks"):
        Settings(
            _env_file=None,
            app_env="production",
            auth_secret="z" * 64,
            cors_origins="https://aisub.cutdee.com",
            trusted_hosts="aisub.cutdee.com,127.0.0.1,localhost",
            guest_enabled=True,
            gallery_enabled=False,
            webhooks_enabled=False,
            realtime_enabled=False,
            whisper_model="small",
            subtitle_model_allowlist="small",
        )


def test_spellfix_aliases_share_one_fail_closed_gate() -> None:
    from app.config import Settings

    disabled = Settings(
        _env_file=None,
        AUTOSU_MINIMAX_SPELLFIX_ENABLED="false",
        MINIMAX_API_KEY="provider-secret",
    )
    assert disabled.spellfix_enabled is False
    assert disabled.spellfix_api_key == "provider-secret"


def test_engine_does_not_call_spellfix_provider_when_disabled(monkeypatch) -> None:
    from app.core import autosu_engine
    from app.core.autosu_settings import AutoSuSettings

    monkeypatch.setattr(autosu_engine.app_settings, "spellfix_enabled", False)
    monkeypatch.setattr(autosu_engine.app_settings, "spellfix_api_key", "provider-secret")
    monkeypatch.setattr(
        autosu_engine,
        "_minimax_spellfix_batch",
        lambda *args, **kwargs: pytest.fail("disabled spellfix called the provider"),
    )
    cues = [(0.0, 1.0, "hello")]
    configured = AutoSuSettings(ai_spellfix_before_burn=True)

    assert autosu_engine._apply_minimax_spellfix(cues, configured, lambda _: None) == cues


def test_guest_is_disabled_and_refresh_tokens_rotate(api_env) -> None:
    client = api_env.client

    guest = client.post("/api/auth/guest")
    assert guest.status_code == 404
    assert guest.json() == {"detail": "guest_login_disabled"}

    session = _register(client)
    rotated = client.post(
        "/api/auth/refresh", json={"refresh_token": session.refresh_token}
    )
    assert rotated.status_code == 200, rotated.text
    rotated_body = rotated.json()
    assert set(rotated_body) == {
        "access_token",
        "refresh_token",
        "access_expires_at",
        "refresh_expires_at",
    }
    assert rotated_body["refresh_token"] != session.refresh_token

    replay = client.post(
        "/api/auth/refresh", json={"refresh_token": session.refresh_token}
    )
    assert replay.status_code == 401
    assert replay.json() == {"detail": "invalid_refresh_token"}


def test_password_change_requires_and_verifies_current_password(api_env) -> None:
    client = api_env.client
    session = _register(client)

    legacy_field = client.post(
        "/api/auth/change-password",
        headers=session.headers,
        json={"old_password": OLD_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert legacy_field.status_code == 422

    wrong_current = client.post(
        "/api/auth/change-password",
        headers=session.headers,
        json={
            "current_password": "Definitely-Wrong-Password!",
            "new_password": NEW_PASSWORD,
        },
    )
    assert wrong_current.status_code == 401
    assert wrong_current.json() == {"detail": "invalid_credentials"}

    changed = client.post(
        "/api/auth/change-password",
        headers=session.headers,
        json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json() == {"ok": True}

    revoked_refresh = client.post(
        "/api/auth/refresh", json={"refresh_token": session.refresh_token}
    )
    assert revoked_refresh.status_code == 401

    old_login = client.post(
        "/api/auth/login", json={"email": session.email, "password": OLD_PASSWORD}
    )
    assert old_login.status_code == 401
    new_login = client.post(
        "/api/auth/login", json={"email": session.email, "password": NEW_PASSWORD}
    )
    assert new_login.status_code == 200, new_login.text


def test_upload_manifest_enforces_declaration_ownership_integrity_and_opacity(api_env) -> None:
    client = api_env.client
    owner = _register(client)
    stranger = _register(client)
    content = b"abcdefghij"

    empty = client.post(
        "/api/uploads/init",
        headers=owner.headers,
        json={"filename": "empty.mp4", "size": 0},
    )
    assert empty.status_code == 400
    assert empty.json() == {"detail": "invalid_file_size"}

    oversized = client.post(
        "/api/uploads/init",
        headers=owner.headers,
        json={"filename": "large.mp4", "size": 1025},
    )
    assert oversized.status_code == 413
    assert oversized.json() == {"detail": "file_too_large"}

    initialized = client.post(
        "/api/uploads/init",
        headers=owner.headers,
        json={"filename": "manifest.mp4", "size": len(content)},
    )
    assert initialized.status_code == 200, initialized.text
    descriptor = initialized.json()
    upload_id = descriptor["upload_id"]
    assert descriptor["chunk_size"] == 4
    assert descriptor["expected_chunks"] == 3
    assert not ({"path", "input_path", "absolute_path"} & set(descriptor))

    other_owner_chunk = client.post(
        f"/api/uploads/{upload_id}/chunk",
        params={"index": 0},
        headers=stranger.headers,
        content=content[:4],
    )
    assert other_owner_chunk.status_code == 404
    assert other_owner_chunk.json() == {"detail": "upload_not_found"}

    other_owner_complete = client.post(
        f"/api/uploads/{upload_id}/complete", headers=stranger.headers
    )
    assert other_owner_complete.status_code == 404

    wrong_size = client.post(
        f"/api/uploads/{upload_id}/chunk",
        params={"index": 0},
        headers=owner.headers,
        content=content[:3],
    )
    assert wrong_size.status_code == 400
    assert wrong_size.json() == {"detail": "chunk_size_mismatch"}

    for index, chunk in enumerate((content[:4], content[4:8], content[8:])):
        stored = client.post(
            f"/api/uploads/{upload_id}/chunk",
            params={"index": index},
            headers=owner.headers,
            content=chunk,
        )
        assert stored.status_code == 200, stored.text

    base = api_env.upload_dir / str(owner.user_id) / upload_id
    manifest_path = base / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["user_id"] == owner.user_id
    assert manifest["expected_size"] == len(content)
    assert manifest["chunks"]["1"]["sha256"] == hashlib.sha256(content[4:8]).hexdigest()

    # Corrupt a stored chunk after its digest has been recorded.  Completion
    # must fail closed, and must still succeed after the bytes are restored.
    second_chunk = base / "chunk_000001.part"
    second_chunk.write_bytes(b"XXXX")
    corrupt = client.post(
        f"/api/uploads/{upload_id}/complete", headers=owner.headers
    )
    assert corrupt.status_code == 409
    assert corrupt.json() == {"detail": "chunk_integrity_mismatch"}

    second_chunk.write_bytes(content[4:8])
    completed = client.post(
        f"/api/uploads/{upload_id}/complete", headers=owner.headers
    )
    assert completed.status_code == 200, completed.text
    completed_body = completed.json()
    assert completed_body == {
        "upload_id": upload_id,
        "filename": "manifest.mp4",
        "size": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "status": "complete",
    }
    assert str(api_env.root) not in json.dumps(completed_body)


def test_jobs_reject_raw_paths_accept_upload_id_once_and_separate_cancel_delete(api_env) -> None:
    client = api_env.client
    session = _register(client)

    raw_path = client.post(
        "/api/jobs",
        headers=session.headers,
        json={"input_path": r"C:\\sensitive\\server\\clip.mp4", "settings": {}},
    )
    assert raw_path.status_code == 400
    assert raw_path.json() == {"detail": "upload_id_required"}

    upload = _completed_upload(client, session, filename="job.mp4")
    created = client.post(
        "/api/jobs",
        headers=session.headers,
        json={"upload_id": upload["upload_id"], "settings": {}},
    )
    assert created.status_code == 200, created.text
    job = created.json()["job"]
    assert job["status"] == "pending"
    assert job["input_path"] == ""
    assert job["input_filename"] == "job.mp4"

    reused = client.post(
        "/api/jobs",
        headers=session.headers,
        json={"upload_id": upload["upload_id"], "settings": {}},
    )
    assert reused.status_code == 409
    assert reused.json() == {"detail": "upload_already_used"}

    delete_pending = client.delete(f"/api/jobs/{job['id']}", headers=session.headers)
    assert delete_pending.status_code == 409
    assert delete_pending.json() == {"detail": "cancel_job_before_delete"}

    cancelled = client.post(
        f"/api/jobs/{job['id']}/cancel", headers=session.headers
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json() == {"ok": True, "job_id": job["id"], "status": "cancelled"}

    observed = client.get(f"/api/jobs/{job['id']}", headers=session.headers)
    assert observed.status_code == 200
    assert observed.json()["status"] == "cancelled"

    deleted = client.delete(f"/api/jobs/{job['id']}", headers=session.headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["ok"] is True
    assert deleted.json()["deleted"] == 1

    missing = client.get(f"/api/jobs/{job['id']}", headers=session.headers)
    assert missing.status_code == 404


def test_gallery_and_webhooks_are_fail_closed(api_env) -> None:
    client = api_env.client
    session = _register(client)

    gallery = client.get("/api/gallery/recent")
    assert gallery.status_code == 404
    assert gallery.json() == {"detail": "gallery_disabled"}

    webhooks = client.get("/api/me/webhooks", headers=session.headers)
    assert webhooks.status_code == 404
    assert webhooks.json() == {"detail": "webhooks_disabled"}


def test_sqlite_placeholders_support_api_token_crud_and_bearer_auth(api_env) -> None:
    client = api_env.client
    session = _register(client)

    created = client.post(
        "/api/me/tokens", headers=session.headers, json={"name": "sqlite-smoke"}
    )
    assert created.status_code == 201, created.text
    token = created.json()
    assert token["token"].startswith("asu_")

    token_auth = {"Authorization": f"Bearer {token['token']}"}
    me = client.get("/api/auth/me", headers=token_auth)
    assert me.status_code == 200, me.text
    assert me.json()["id"] == session.user_id

    listed = client.get("/api/me/tokens", headers=session.headers)
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()] == [token["id"]]
    assert all("token" not in item for item in listed.json())

    revoked = client.delete(
        f"/api/me/tokens/{token['id']}", headers=session.headers
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json() == {"ok": True, "deleted_id": token["id"]}

    rejected = client.get("/api/auth/me", headers=token_auth)
    assert rejected.status_code == 401
