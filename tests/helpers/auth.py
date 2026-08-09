"""Auth helpers — guest, register, login, JWT roundtrip.

Use as:
    from tests.helpers.auth import guest_token, register_user, login

Usage in L2:
    def test_xxx(client):
        token = guest_token(client)
        r = client.get("/api/jobs", headers={"Authorization": f"Bearer {token}"})

Usage in L3 (Playwright):
    from tests.helpers.auth import inject_guest_session
    page.add_init_script(inject_guest_session(token))
"""
from __future__ import annotations

import time
import uuid
from typing import Optional

import httpx


def guest_token(client: httpx.Client) -> str:
    """Get a guest JWT — REG-9: must NOT collide with valid localStorage."""
    r = client.post("/api/auth/guest")
    r.raise_for_status()
    return r.json()["access_token"]


def register_user(
    client: httpx.Client,
    email: Optional[str] = None,
    password: str = "Test1234!",
) -> dict:
    """Register a fresh user. Returns {user, access_token, refresh_token}."""
    if email is None:
        email = f"test_{uuid.uuid4().hex[:8]}@autosu.test"
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": "Test User"},
    )
    r.raise_for_status()
    return r.json()


def login(client: httpx.Client, email: str, password: str) -> dict:
    """Login and get JWT pair."""
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    r.raise_for_status()
    return r.json()


def refresh_tokens(client: httpx.Client, refresh_token: str) -> dict:
    """Exchange refresh_token for new access+refresh."""
    r = client.post("/api/auth/refresh", json={"refresh_token": refresh_token})
    r.raise_for_status()
    return r.json()


def auth_header(token: str) -> dict:
    """Build Authorization header dict."""
    return {"Authorization": f"Bearer {token}"}


# -----------------------------------------------------------------------------
# Playwright (L3) — inject session into localStorage
# REG-22: must set autosu_auth_v1 (not just access_token) with full JSON
# -----------------------------------------------------------------------------

def inject_guest_session_js(token_data: dict) -> str:
    """JS code to inject into Playwright's add_init_script().

    Must run BEFORE the page scripts so they see the session.
    """
    import json
    return f"""
    (() => {{
        const session = {json.dumps(token_data)};
        localStorage.setItem('autosu_auth_v1', JSON.stringify(session));
    }})();
    """


def browser_login_as_guest(page, base_url: str) -> str:
    """Trigger a guest login via the page itself, return access_token.

    Used in E2E tests where you want the real flow.
    """
    page.goto(base_url)
    page.wait_for_load_state("domcontentloaded")
    # Page auto-calls /api/auth/guest on load
    for _ in range(20):
        stored = page.evaluate("() => localStorage.getItem('autosu_auth_v1')")
        if stored:
            import json
            return json.loads(stored).get("access_token", "")
        time.sleep(0.5)
    raise RuntimeError("Guest login did not populate localStorage within 10s")
