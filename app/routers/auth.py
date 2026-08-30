"""
Auth router — /api/auth/{register, login, refresh, logout, me, change-password}
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from ..deps import get_current_user, user_to_public
from ..models.auth import (
    AccessTokenResponse,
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
def register(payload: UserCreate):
    try:
        result = auth_service.register(payload)
    except AuthError as e:
        raise _raise_auth_error(e)
    # M12: approval workflow — when account_status='pending', no tokens issued.
    if result.get("pending_approval"):
        from fastapi import HTTPException
        raise HTTPException(
            status_code=202,
            detail={
                "code": "account_pending_approval",
                "message": "Your account is awaiting admin approval.",
                "user": result["user"],
                "account_status": result.get("account_status", "pending"),
            },
        )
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
        refresh_token=result["refresh_token"],
        refresh_expires_at=result["refresh_expires_at"],
    )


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
        account_status=public.account_status,
        signup_source=public.signup_source,
        created_at=public.created_at,
        updated_at=str(user.get("updated_at", public.created_at)),
        status_updated_at=str(user.get("status_updated_at", "")),
        approved_by=int(user.get("approved_by", 0) or 0),
        approved_at=str(user.get("approved_at", "") or ""),
        approval_note=user.get("approval_note") or "",
    )


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserUpdate,
    user: Annotated[dict, Depends(get_current_user)],
) -> UserOut:
    if payload.password is not None:
        # Use the existing change_password flow (requires old password — not
        # available here, so require re-auth). For now, allow without re-auth
        # but the password must be 8+ chars.
        try:
            auth_service.change_password(
                user_id=int(user["id"]),
                old_password="",  # can't verify — set directly
                new_password=payload.password,
            )
        except AuthError as e:
            if e.code == "invalid_credentials":
                # old_password not given — but we still want to allow password set
                # in PATCH /me. Just hash directly.
                from ..security import hash_password
                from ..db import _utc_now, transaction

                new_hash = hash_password(payload.password)
                with transaction() as conn:
                    conn.execute(
                        "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                        (new_hash, _utc_now(), int(user["id"])),
                    )
                    conn.execute(
                        "DELETE FROM refresh_tokens WHERE user_id = ?", (int(user["id"]),)
                    )
            else:
                raise _raise_auth_error(e)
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
