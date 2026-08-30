"""Admin router — user management (C7, M12).

Exposes auth_service.list_users / set_user_role / set_user_status /
set_account_status / count_users via REST endpoints, guarded by
the `require_admin` dependency.

Endpoints
  GET   /api/admin/users                 — list users (optional ?account_status=)
  GET   /api/admin/users/{id}            — get single user
  PATCH /api/admin/users/{id}/role       — change role
  PATCH /api/admin/users/{id}/status     — change `status` (active/suspended)
  POST  /api/admin/users/{id}/approval   — approve/reject/disable/pending
  GET   /api/admin/stats                 — user counts by status
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..deps import require_admin
from ..models.user import UserOut, UserPublic
from ..services import auth_service


router = APIRouter(prefix="/api/admin", tags=["admin"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class UserListItem(BaseModel):
    id: int
    email: str
    display_name: str
    role: str
    plan: str
    status: str
    account_status: str = "approved"
    signup_source: str = "local"
    approved_by: int = 0
    approved_at: str = ""
    status_updated_at: str = ""
    created_at: str = ""


class UserListResponse(BaseModel):
    users: list[UserListItem]
    total: int
    pending_count: int = 0


class RoleUpdate(BaseModel):
    role: str = Field(pattern="^(user|admin|guest|owner|superadmin)$")


class StatusUpdate(BaseModel):
    status: str = Field(pattern="^(active|suspended)$")


class ApprovalAction(BaseModel):
    """M12 — change account_status (approval workflow)."""
    action: Literal["approve", "reject", "disable", "pending"]
    note: str = Field(default="", max_length=500)


class AdminStats(BaseModel):
    total_users: int
    active_users: int
    pending_users: int
    rejected_users: int
    disabled_users: int
    ts: str


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.get("/users", response_model=UserListResponse)
def admin_list_users(
    _: Annotated[dict, Depends(require_admin)],
    limit: int = 50,
    offset: int = 0,
    account_status: Optional[str] = None,
) -> UserListResponse:
    users = auth_service.list_users(limit=limit, offset=offset, account_status=account_status)
    total = auth_service.count_users()
    pending = auth_service.count_users(account_status="pending")
    return UserListResponse(
        users=[UserListItem(**u.model_dump()) for u in users],
        total=total,
        pending_count=pending,
    )


@router.get("/users/{user_id}", response_model=UserPublic)
def admin_get_user(
    user_id: int,
    _: Annotated[dict, Depends(require_admin)],
) -> UserPublic:
    from ..services.auth_service import _user_by_id  # noqa: WPS433
    user = _user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="user not found")
    return auth_service._row_to_public(user)


@router.patch("/users/{user_id}/role", response_model=UserPublic)
def admin_set_role(
    user_id: int,
    payload: RoleUpdate,
    _: Annotated[dict, Depends(require_admin)],
) -> UserPublic:
    try:
        updated = auth_service.set_user_role(user_id, payload.role)
    except auth_service.AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code)
    if not updated:
        raise HTTPException(status_code=404, detail="user not found")
    return updated


@router.patch("/users/{user_id}/status", response_model=UserPublic)
def admin_set_status(
    user_id: int,
    payload: StatusUpdate,
    _: Annotated[dict, Depends(require_admin)],
) -> UserPublic:
    try:
        updated = auth_service.set_user_status(user_id, payload.status)
    except auth_service.AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code)
    if not updated:
        raise HTTPException(status_code=404, detail="user not found")
    return updated


@router.post("/users/{user_id}/approval", response_model=UserPublic)
def admin_set_approval(
    user_id: int,
    payload: ApprovalAction,
    actor: Annotated[dict, Depends(require_admin)],
) -> UserPublic:
    """Approve / reject / disable / re-queue a user account.

    M12 — port of tt2026online admin approval workflow.

    The `action` field is the verb form (approve/reject/disable/pending);
    we map it to the past-tense status name (approved/rejected/disabled/pending).
    """
    action_to_status = {
        "approve": "approved",
        "reject": "rejected",
        "disable": "disabled",
        "pending": "pending",
    }
    new_status = action_to_status.get(payload.action)
    if not new_status:
        raise HTTPException(status_code=400, detail="invalid action")
    try:
        updated = auth_service.set_account_status(
            user_id=user_id,
            new_status=new_status,
            actor_id=int(actor["id"]),
            note=payload.note,
        )
    except auth_service.AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code)
    if not updated:
        raise HTTPException(status_code=404, detail="user not found")
    return updated


@router.get("/stats", response_model=AdminStats)
def admin_stats(_: Annotated[dict, Depends(require_admin)]) -> AdminStats:
    """Quick admin dashboard: user counts by account_status."""
    return AdminStats(
        total_users=auth_service.count_users(),
        active_users=auth_service.count_users(account_status="approved"),
        pending_users=auth_service.count_users(account_status="pending"),
        rejected_users=auth_service.count_users(account_status="rejected"),
        disabled_users=auth_service.count_users(account_status="disabled"),
        ts=datetime.now(timezone.utc).isoformat(),
    )


__all__ = ["router"]