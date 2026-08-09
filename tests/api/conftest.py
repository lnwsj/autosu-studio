"""Shared fixtures for L2 API tests.

Provides:
- `client`: httpx + ASGITransport (no real server, fast)
- `auth_token`: guest JWT
- `auth_headers`: dict with Authorization header
- `tiny_video`: 5s 480p MP4 (cached on disk)
"""
from __future__ import annotations

import pytest

from tests.helpers.auth import guest_token as _guest_token


@pytest.fixture
def auth_token(client) -> str:
    """A guest JWT for the current test."""
    return _guest_token(client)


@pytest.fixture
def auth_headers(auth_token: str) -> dict:
    """Authorization header dict with Bearer token."""
    return {"Authorization": f"Bearer {auth_token}"}
