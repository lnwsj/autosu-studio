"""Shared pytest fixtures for autosu-studio tests."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Redirect DB_PATH to a fresh SQLite file in tmp_path and ensure dir exists."""
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "test.db"
    monkeypatch.setenv("APP_DB_PATH", str(db_path))
    monkeypatch.setenv("APP_DATA_DIR", str(data_dir))
    # Default: do NOT require admin approval (override if the host env has it on).
    monkeypatch.setenv("APP_AUTH_REQUIRE_APPROVAL", "0")
    # Fix the JWT secret so tokens survive module re-imports across tests.
    monkeypatch.setenv("APP_AUTH_SECRET", "test-secret-for-pytest-only-not-secure")

    # Force-reload app.db with the new env (it caches DB_PATH at import time).
    for mod in list(sys.modules):
        if mod == "app.db" or mod.startswith("app."):
            del sys.modules[mod]

    import app.db as _db_mod
    import app.config as _cfg_mod
    import app.security as _sec_mod

    _cfg_mod.DB_PATH = db_path
    # Pin the secret on the (newly reloaded) settings object so JWTs survive
    # re-imports across tests within the same session.
    _cfg_mod.settings.auth_secret = "test-secret-for-pytest-only-not-secure"
    _sec_mod.settings.auth_secret = "test-secret-for-pytest-only-not-secure"
    _db_mod.init_schema()

    yield {
        "data_dir": data_dir,
        "db_path": db_path,
    }


# Backward-compat alias — older tests use `fresh_db`.
@pytest.fixture
def fresh_db(temp_db):
    return temp_db
