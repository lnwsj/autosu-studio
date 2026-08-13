"""Plan middleware — injects user plan + feature flags into request state.

Adds to every request:
- `request.state.user_plan` — str: "free" | "pro" | "admin" | "anonymous"
- `request.state.user_features` — dict[str, bool]: feature name → access
- `request.state.user` — dict | None: full user record (when available)

PERFORMANCE-CRITICAL: This middleware must NOT add DB lookups that block.
The endpoint's `get_current_user` dependency will do the full DB lookup.
The middleware only:
1. Inspects the JWT payload (no DB) to get user_id + role + plan
2. For non-JWT/API tokens, does a single SELECT (cached in request.state)
3. Caches the result so `get_current_user` can reuse it (no double lookup)

This avoids the "database is locked" issue that occurred when the middleware
ran an extra user lookup per request, racing with auth fixture writes.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from ..security import decode_access_token
from ..services.feature_flags import Feature, get_user_features

_log = logging.getLogger(__name__)

# Paths that don't need plan lookup (public/auth/static/health)
_PUBLIC_PATH_PREFIXES = (
    "/static/",
    "/api/auth/",
    "/api/healthz",
    "/api/openapi.json",
    "/api/docs",
    "/api/redoc",
    "/favicon",
)


def _is_public_path(path: str) -> bool:
    return any(path.startswith(p) for p in _PUBLIC_PATH_PREFIXES)


def _resolve_user_optional(request: Request) -> dict[str, Any] | None:
    """Resolve user from request without raising 401.

    Tries (in order):
    1. JWT access token — no DB needed, payload has user_id/role/plan
    2. API token (asu_*) — needs DB lookup
    3. Returns None if no valid auth

    Caches result on request.state.user so get_current_user can reuse it.
    """
    # Check cache first
    cached = getattr(request.state, "user", None)
    if cached is not None:
        return cached
    if getattr(request.state, "_user_lookup_done", False):
        return None  # already tried, no user found

    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        request.state._user_lookup_done = True
        return None

    token = auth.split(" ", 1)[1].strip()

    # 1) Try JWT access token (no DB needed)
    payload = decode_access_token(token)
    if payload:
        user_id = int(payload.get("sub", 0) or 0)
        if user_id:
            # Build a "lite" user dict from JWT claims
            # Endpoint will do the full DB lookup if it needs more
            user = {
                "id": user_id,
                "role": str(payload.get("role", "user")).lower(),
                "plan": str(payload.get("plan", "free")).lower(),
            }
            request.state.user = user
            request.state._user_lookup_done = True
            return user

    # 2) API token (needs DB)
    if token.startswith("asu_"):
        try:
            import hashlib as _hl
            from ..db import get_connection
            token_hash = _hl.sha256(token.encode("utf-8")).hexdigest()
            conn = get_connection()
            # Get FULL user (so endpoint doesn't need to re-lookup)
            row = conn.execute(
                "SELECT u.id, u.email, u.display_name, u.role, u.plan, u.status, "
                "u.created_at, u.updated_at "
                "FROM api_tokens t JOIN users u ON u.id = t.user_id "
                "WHERE t.token_hash = ?",
                (token_hash,),
            ).fetchone()
            if row:
                user = dict(row)
                user["id"] = int(user["id"])
                user["role"] = str(user.get("role", "user")).lower()
                user["plan"] = str(user.get("plan", "free")).lower()
                request.state.user = user
                request.state._user_lookup_done = True
                return user
        except Exception as e:
            # Don't let middleware break the request
            _log.debug(f"plan middleware API token lookup failed: {e}")

    request.state._user_lookup_done = True
    return None


class PlanMiddleware(BaseHTTPMiddleware):
    """Inject plan + features into request.state for every request.

    Uses JWT-payload-only lookup for speed (no DB hit on hot path).
    For non-JWT/API-token auth, does a single DB lookup that is then
    cached and reused by get_current_user.
    """

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        # Default: anonymous
        request.state.user_plan = "anonymous"
        request.state.user_features = {f.value: False for f in Feature}
        request.state.user = None
        request.state._user_lookup_done = False

        # Skip public paths (perf)
        if _is_public_path(request.url.path):
            return await call_next(request)

        # Try to resolve user
        try:
            user = _resolve_user_optional(request)
            if user:
                plan = str(user.get("plan", "free")).lower()
                role = str(user.get("role", "user")).lower()
                # Admin is a role, not a plan — represent as "admin"
                request.state.user_plan = "admin" if role == "admin" else plan
                request.state.user_features = get_user_features(user)
        except Exception as e:
            # Don't let middleware break the request
            _log.debug(f"plan middleware skipped: {e}")

        return await call_next(request)
