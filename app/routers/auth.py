"""
Auth router — /api/auth/{register, login, refresh, logout, me, change-password}
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from ..deps import get_current_user, user_to_public
from ..models.auth import (
    AccessTokenResponse,
    ChangePasswordRequest,
    LogoutRequest,
    RefreshRequest,
    TokenPair,
)
from ..models.user import UserCreate, UserLogin, UserOut, UserUpdate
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
    try:
        result = auth_service.guest_or_existing()
    except AuthError as e:
        raise _raise_auth_error(e)
    return TokenPair(**result)


@router.post("/refresh", response_model=AccessTokenResponse)
def refresh(payload: RefreshRequest) -> AccessTokenResponse:
    try:
        result = auth_service.refresh(payload.refresh_token)
    except AuthError as e:
        raise _raise_auth_error(e)
    return AccessTokenResponse(
        access_token=result["access_token"],
        access_expires_at=result["access_expires_at"],
    )


@router.post("/logout")
def logout(payload: LogoutRequest) -> dict:
    auth_service.logout(payload.refresh_token)
    return {"ok": True}


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Change the current user's password. Requires the old password.

    On success, all refresh tokens for this user are revoked (forces re-login
    on other devices).
    """
    try:
        auth_service.change_password(
            user_id=int(user["id"]),
            old_password=payload.old_password,
            new_password=payload.new_password,
        )
    except AuthError as e:
        raise _raise_auth_error(e)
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
    # SECURITY FIX (2026-08-08): reject password changes via PATCH /me.
    # Password changes MUST go through POST /api/auth/change-password which
    # verifies the current password. Allowing password set here is a takeover
    # vector — any party with a valid JWT (incl. freshly-minted guest) could
    # lock the real owner out.
    if payload.password is not None:
        raise HTTPException(
            status_code=400,
            detail="use POST /api/auth/change-password to change password",
        )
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


def _utc_now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()
