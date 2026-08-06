"""
Auth router — /api/auth/{register, login, refresh, logout, me, change-password}
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from ..config import settings
from ..deps import get_current_user, user_to_public
from ..models.auth import (
    LogoutRequest,
    RefreshRequest,
    TokenPair,
    TokenRefreshResponse,
)
from ..models.user import PasswordChangeRequest, UserCreate, UserLogin, UserOut, UserUpdate
from ..services import auth_service
from ..services.auth_service import AuthError


router = APIRouter(prefix="/api/auth", tags=["auth"])


def _raise_auth_error(e: AuthError) -> "HTTPException":
    return HTTPException(status_code=e.status_code, detail=e.code)


@router.post("/register", response_model=TokenPair)
def register(payload: UserCreate) -> TokenPair:
    try:
        result = auth_service.register(payload)
    except AuthError as e:
        raise _raise_auth_error(e)
    return TokenPair(**result)


@router.post("/login", response_model=TokenPair)
def login(payload: UserLogin) -> TokenPair:
    try:
        result = auth_service.login(payload.email, payload.password)
    except AuthError as e:
        raise _raise_auth_error(e)
    return TokenPair(**result)


@router.post("/guest", response_model=TokenPair)
def guest_login() -> TokenPair:
    """Instantly create (or reuse) a guest account — no email/password needed.

    Returns the same TokenPair as login. Client should store the access_token
    just like a normal session. The user has role='guest' in the database and
    is fully functional (can create jobs, list them, etc.).
    """
    if not settings.guest_enabled:
        raise HTTPException(status_code=404, detail="guest_login_disabled")
    try:
        result = auth_service.guest_or_existing()
    except AuthError as e:
        raise _raise_auth_error(e)
    return TokenPair(**result)


@router.post("/refresh", response_model=TokenRefreshResponse)
def refresh(payload: RefreshRequest) -> TokenRefreshResponse:
    try:
        result = auth_service.refresh(payload.refresh_token)
    except AuthError as e:
        raise _raise_auth_error(e)
    return TokenRefreshResponse(**result)


@router.post("/logout")
def logout(payload: LogoutRequest) -> dict:
    auth_service.logout(payload.refresh_token)
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: Annotated[dict, Depends(get_current_user)]) -> UserOut:
    public = user_to_public(user)
    return UserOut(
        id=public.id,
        email=public.email,
        display_name=public.display_name,
        role=public.role,
        plan=public.plan,
        status=public.status,
        created_at=public.created_at,
        updated_at=str(user.get("updated_at", public.created_at)),
    )


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserUpdate,
    user: Annotated[dict, Depends(get_current_user)],
) -> UserOut:
    public = auth_service.update_profile(
        user_id=int(user["id"]),
        display_name=payload.display_name,
    )
    return UserOut(
        id=public.id,
        email=public.email,
        display_name=public.display_name,
        role=public.role,
        plan=public.plan,
        status=public.status,
        created_at=public.created_at,
        updated_at=_utc_now_iso(),
    )


@router.post("/change-password")
def change_password(
    payload: PasswordChangeRequest,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Change a password only after verifying the current credential."""
    try:
        auth_service.change_password(
            user_id=int(user["id"]),
            old_password=payload.current_password,
            new_password=payload.new_password,
        )
    except AuthError as e:
        raise _raise_auth_error(e)
    return {"ok": True}


def _utc_now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()
