"""
FastAPI dependencies.

`current_user` — require a valid Bearer token. Raises 401 otherwise.
`current_user_optional` — return user if valid, else None.
`require_admin` — require admin role.

All token→user resolution delegates to `app.security.user_from_token`.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer

from .db import get_connection
from .models.user import UserPublic
from .security import hash_refresh_token, user_from_token


_bearer = HTTPBearer(auto_error=False)


def _user_from_request(request: Request, required: bool) -> dict | None:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        if required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="missing bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return None
    token = auth.split(" ", 1)[1].strip()
    user = user_from_token(token)
    if not user:
        if required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="invalid or expired token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return None
    if str(user.get("status", "active")).lower() == "suspended":
        if required:
            raise HTTPException(status_code=403, detail="account suspended")
        return None
    return user


def get_current_user(request: Request) -> dict:
    """Hard-required auth — raises 401 if missing/invalid."""
    user = _user_from_request(request, required=True)
    if not user:
        raise HTTPException(status_code=401, detail="unauthorized")
    return user


def get_current_user_optional(request: Request) -> dict | None:
    """Soft auth — returns user dict or None."""
    return _user_from_request(request, required=False)


def require_admin(user: Annotated[dict, Depends(get_current_user)]) -> dict:
    """Hard-required admin role."""
    if str(user.get("role", "")).lower() != "admin":
        raise HTTPException(status_code=403, detail="admin required")
    return user


def user_to_public(user: dict) -> UserPublic:
    return UserPublic(
        id=int(user["id"]),
        email=str(user["email"]),
        display_name=str(user.get("display_name", "")),
        role=str(user.get("role", "user")),  # type: ignore[arg-type]
        plan=str(user.get("plan", "free")),  # type: ignore[arg-type]
        status=str(user.get("status", "active")),  # type: ignore[arg-type]
        created_at=str(user.get("created_at", "")),
    )


def verify_refresh_token(raw: str) -> dict | None:
    """Look up a refresh token by its hash. Returns the row dict or None."""
    digest = hash_refresh_token(raw)
    conn = get_connection()
    row = conn.execute(
        "SELECT rt.id, rt.user_id, rt.expires_at, u.id AS u_id, u.email, u.display_name, "
        "u.role, u.plan, u.status, u.created_at "
        "FROM refresh_tokens rt JOIN users u ON u.id = rt.user_id "
        "WHERE rt.token_hash = ?",
        (digest,),
    ).fetchone()
    if not row:
        return None
    # expiry check
    from datetime import datetime, timezone

    try:
        exp = datetime.fromisoformat(str(row["expires_at"]).replace("Z", "+00:00"))
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < datetime.now(timezone.utc):
            return None
    except Exception:
        return None
    return dict(row)


__all__ = [
    "get_current_user",
    "get_current_user_optional",
    "require_admin",
    "user_to_public",
    "verify_refresh_token",
]
