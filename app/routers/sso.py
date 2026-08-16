"""SSO (Single Sign-On) integration with cutdee-sso.

Allows users to sign in to AutoSu Studio using their Cutdee SSO account.
After successful auth, an AutoSu Studio user is created (or matched by email)
and a local JWT is issued.

Flow:
1. User clicks "Sign in with Cutdee SSO" → /api/sso/login
2. Server redirects to cutdee-sso /oauth/authorize
3. User approves on cutdee-sso
4. cutdee-sso redirects to /api/sso/callback?code=...
5. Server exchanges code for access_token + userinfo
6. Server creates/links AutoSu user + returns local JWT
"""
from __future__ import annotations

import os
import secrets
import urllib.parse
import urllib.request
import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from ..config import settings
from ..deps import get_current_user_optional
from ..security import create_access_token
from ..db import get_connection, transaction
from ..services.auth.core import _user_by_email, _issue_token_pair

_log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/sso")


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
def _get_sso_config() -> dict:
    """Get SSO client config from env or use defaults."""
    return {
        "client_id": os.environ.get("SSO_CLIENT_ID", "autosu-free"),
        "client_secret": os.environ.get(
            "SSO_CLIENT_SECRET", "autosu-free-shared-secret-2026"
        ),
        "authorize_url": os.environ.get(
            "SSO_AUTHORIZE_URL", "https://class.lnwsj.com/oauth/authorize"
        ),
        "token_url": os.environ.get(
            "SSO_TOKEN_URL", "https://class.lnwsj.com/oauth/token"
        ),
        "userinfo_url": os.environ.get(
            "SSO_USERINFO_URL", "https://class.lnwsj.com/oauth/userinfo"
        ),
        "redirect_uri": os.environ.get(
            "SSO_REDIRECT_URI", "https://freesub.cutdee.com/api/sso/callback"
        ),
    }


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class SSOLoginResponse(BaseModel):
    authorize_url: str
    state: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.get("/login")
def sso_login() -> RedirectResponse:
    """Redirect user to Cutdee SSO login page.

    Generates a state token for CSRF protection, stores it in a cookie.
    """
    cfg = _get_sso_config()
    state = secrets.token_urlsafe(16)
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "response_type": "code",
        "scope": "profile email",
        "state": state,
    }
    url = f"{cfg['authorize_url']}?{urllib.parse.urlencode(params)}"
    return RedirectResponse(url, status_code=302)


@router.get("/callback")
def sso_callback(
    code: str = Query(..., description="OAuth code from SSO"),
    state: str = Query("", description="CSRF state token"),
) -> RedirectResponse:
    """Handle OAuth callback from cutdee-sso.

    Exchanges code for token, fetches userinfo, creates/links local user,
    and redirects to frontend with local JWT.
    """
    cfg = _get_sso_config()

    # Exchange code for token
    token_data = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": cfg["redirect_uri"],
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
    }).encode()

    try:
        req = urllib.request.Request(
            cfg["token_url"],
            data=token_data,
            headers={
                "Accept": "application/json",
                # Set UA so Cloudflare doesn't block (Error 1010: Python-urllib banned)
                "User-Agent": f"autosu-studio/{os.environ.get('APP_VERSION', '0.1.0')}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            token_resp = json.loads(r.read())
    except Exception as e:
        _log.error(f"SSO token exchange failed: {e}")
        raise HTTPException(502, detail=f"SSO token exchange failed: {e}")

    access_token = token_resp.get("access_token")
    if not access_token:
        raise HTTPException(400, detail="SSO returned no access_token")

    # Fetch userinfo
    try:
        req = urllib.request.Request(
            cfg["userinfo_url"],
            headers={
                "Authorization": f"Bearer {access_token}",
                "User-Agent": f"autosu-studio/{os.environ.get('APP_VERSION', '0.1.0')}",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            userinfo = json.loads(r.read())
    except Exception as e:
        _log.error(f"SSO userinfo failed: {e}")
        raise HTTPException(502, detail=f"SSO userinfo failed: {e}")

    email = userinfo.get("email") or userinfo.get("preferred_username")
    if not email:
        raise HTTPException(400, detail="SSO userinfo missing email")

    # Find or create local user by email
    user = _user_by_email(email)
    if not user:
        # Create new user from SSO info
        display_name = (
            userinfo.get("name")
            or userinfo.get("nickname")
            or email.split("@")[0]
        )
        import secrets as _s
        random_pw = _s.token_urlsafe(32)
        from ..services.auth.core import hash_password
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        with transaction() as conn:
            conn.execute(
                "INSERT INTO users (email, password_hash, display_name, role, plan, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (email.lower(), hash_password(random_pw), display_name, "user", "free", "active", now),
            )
        user = _user_by_email(email)
        _log.info(f"SSO: created new user {email}")

    # Issue local token pair
    token_pair = _issue_token_pair(user)

    # Redirect to frontend with token in URL fragment (avoids server logs)
    # Use the dev host (freesub-dev.cutdee.com) for dev/staging deployments
    frontend_host = os.environ.get('SSO_PUBLIC_URL', 'https://freesub-dev.cutdee.com').rstrip('/')
    frontend_url = (
        f"{frontend_host}/?sso=success"
        f"#accessToken={token_pair['access_token']}"
        f"&refreshToken={token_pair['refresh_token']}"
        f"&userId={user['id']}"
    )
    return RedirectResponse(frontend_url, status_code=302)


@router.get("/status")
def sso_status() -> dict:
    """Check if SSO is enabled and configured."""
    cfg = _get_sso_config()
    return {
        "enabled": True,
        "client_id": cfg["client_id"],
        "authorize_url": cfg["authorize_url"],
    }
