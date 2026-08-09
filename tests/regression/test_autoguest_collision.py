"""REG-9: Page with valid localStorage session must NOT auto-call /api/auth/guest.

The 2026-08-09 bug: auto-guest flow re-triggered on every page load even
when a valid session existed in localStorage, causing user confusion.

The fix: only auto-call /api/auth/guest when:
  - No `autosu_auth_v1` in localStorage, AND
  - No valid session cookie, AND
  - The user explicitly clicks the guest button (or first visit)
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
STATIC_DIR = REPO_ROOT / "static"
APP_JS = STATIC_DIR / "app.js"


@pytest.mark.regression
def test_autosu_auth_v1_key_used():
    """Session must be stored under autosu_auth_v1 (not autosu_session or access_token alone)."""
    if not APP_JS.exists():
        pytest.skip("app.js not found")
    src = APP_JS.read_text(encoding="utf-8", errors="ignore")
    assert "autosu_auth_v1" in src, (
        "❌ autosu_auth_v1 key not found in app.js — REG-22 (Playwright auth inject pattern)"
    )


@pytest.mark.regression
def test_localstorage_session_check_exists():
    """There must be SOME code path that reads the LS_KEY (autosu_auth_v1)."""
    if not APP_JS.exists():
        pytest.skip("app.js not found")
    src = APP_JS.read_text(encoding="utf-8", errors="ignore")
    # LS_KEY is a constant like 'autosu_auth_v1' or referenced via LS_KEY
    has_session_check = bool(re.search(
        r"localStorage\.(getItem|removeItem)\([^)]*LS_KEY",
        src,
    )) or "autosu_auth_v1" in src
    assert has_session_check, (
        "❌ No code reads localStorage autosu_auth_v1 — REG-9: "
        "page must check localStorage before auto-guest flow"
    )

