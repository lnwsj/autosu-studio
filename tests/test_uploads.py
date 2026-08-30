"""Test the upload router's safety guards.

Specifically:
  - Filename sanitization (path traversal, special chars)
  - Per-chunk cumulative size cap
  - File extension whitelist
"""
import pytest


def test_safe_filename_strips_path():
    from app.routers.uploads import _safe_filename
    # Path traversal blocked
    assert _safe_filename("../../etc/passwd") == "passwd"
    # Empty / whitespace handled
    assert _safe_filename("") != ""
    assert _safe_filename("   ") != ""
    # Special chars replaced with _
    assert "/" not in _safe_filename("foo/bar.mp4")
    # Original alphanumeric + dash/underscore preserved
    assert _safe_filename("My Video 2026.mp4") == "My Video 2026.mp4"


def test_safe_filename_rejects_dangerous_chars():
    from app.routers.uploads import _safe_filename
    out = _safe_filename('evil"; DROP TABLE--.mp4')
    assert ";" not in out or "DROP" not in out  # at minimum, dangerous tokens neutralised
    assert "\\" not in out


def _mint_token() -> str:
    from app.services.auth_service import guest_or_existing
    from app.security import create_access_token
    pair = guest_or_existing()
    u = pair["user"]
    tok, _ = create_access_token(user_id=u["id"], email=u["email"], role=u["role"])
    return tok


def test_init_upload_rejects_oversize(fresh_db):
    """Client says 600 MB > 500 MB cap → 413."""
    from fastapi.testclient import TestClient
    from app.main import app
    tok = _mint_token()
    client = TestClient(app)
    r = client.post(
        "/api/uploads/init",
        json={"filename": "huge.mp4", "size": 600 * 1024 * 1024},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 413, f"expected 413, got {r.status_code}: {r.text}"


def test_init_upload_rejects_bad_extension(fresh_db):
    from fastapi.testclient import TestClient
    from app.main import app
    tok = _mint_token()
    client = TestClient(app)
    r = client.post(
        "/api/uploads/init",
        json={"filename": "malware.exe", "size": 1024},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 400, f"expected 400, got {r.status_code}: {r.text}"
    assert "not allowed" in r.json()["detail"]


def test_init_upload_accepts_valid_video(fresh_db):
    from fastapi.testclient import TestClient
    from app.main import app
    tok = _mint_token()
    client = TestClient(app)
    r = client.post(
        "/api/uploads/init",
        json={"filename": "movie.mp4", "size": 10 * 1024 * 1024},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert "upload_id" in body
    assert body["max_size"] == 500 * 1024 * 1024


def test_chunk_cumulative_size_cap(fresh_db):
    """M8: uploading past MAX_FILE_SIZE must be rejected even if init declared less."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.routers import uploads as up_mod
    MAX = up_mod.MAX_FILE_SIZE
    tok = _mint_token()
    client = TestClient(app)
    # Init declaring a small size but the client tries to send huge chunks.
    r = client.post(
        "/api/uploads/init",
        json={"filename": "big.mp4", "size": 1024},  # declares 1 KB
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200
    upload_id = r.json()["upload_id"]
    # Send chunks until cumulative exceeds MAX_FILE_SIZE.
    chunk_size = 50 * 1024 * 1024  # 50 MB
    too_big_at = (MAX // chunk_size) + 1
    accepted = 0
    rejected = False
    for i in range(too_big_at + 2):
        r = client.post(
            f"/api/uploads/{upload_id}/chunk?index={i}",
            content=b"\x00" * chunk_size,
            headers={"Authorization": f"Bearer {tok}"},
        )
        if r.status_code == 200:
            accepted += 1
        elif r.status_code == 413:
            rejected = True
            break
        else:
            break
    assert rejected, f"expected 413 at some point, got {accepted} accepted then {r.status_code}"
    assert accepted < too_big_at + 2, "should have rejected before exhausting attempts"


def test_input_path_must_be_under_user_upload_dir(fresh_db):
    """M9: a user cannot create a job pointing at another user's file."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.routers import uploads as up_mod
    from app.services.auth_service import guest_or_existing
    from app.security import create_access_token
    from pathlib import Path
    import os

    # Create a file outside the test's user upload dir.
    outside_file = Path(os.environ.get("APP_DATA_DIR", "/tmp")) / "secret.txt"
    outside_file.write_text("TOP SECRET — do not transcribe", encoding="utf-8")

    # Mint a token for a fresh guest.
    pair = guest_or_existing()
    user_id = pair["user"]["id"]
    tok, _ = create_access_token(user_id=user_id, email=pair["user"]["email"], role=pair["user"]["role"])

    client = TestClient(app)
    r = client.post(
        "/api/jobs",
        json={
            "input_path": str(outside_file),
            "input_filename": "secret.txt",
        },
        headers={"Authorization": f"Bearer {tok}"},
    )
    # Should be 403 (forbidden) or 400 — NOT 200.
    assert r.status_code in (400, 403), f"expected 400/403, got {r.status_code}: {r.text}"


def test_input_path_traversal_blocked(fresh_db):
    """M9: ../ escape must be rejected, not silently resolved."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services.auth_service import guest_or_existing
    from app.security import create_access_token

    pair = guest_or_existing()
    user_id = pair["user"]["id"]
    tok, _ = create_access_token(user_id=user_id, email=pair["user"]["email"], role=pair["user"]["role"])

    client = TestClient(app)
    # Try to escape the upload dir with ../../etc/passwd
    r = client.post(
        "/api/jobs",
        json={
            "input_path": f"../../../../etc/passwd",
            "input_filename": "passwd",
        },
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code in (400, 403), f"expected 400/403, got {r.status_code}: {r.text}"