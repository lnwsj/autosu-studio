"""Authentication-related Pydantic schemas."""
from __future__ import annotations

from pydantic import BaseModel, Field

from .user import UserPublic


class TokenPair(BaseModel):
    """Response shape for register/login/guest — both tokens + the user."""
    access_token: str
    refresh_token: str
    access_expires_at: int
    refresh_expires_at: int
    user: UserPublic


class TokenRefreshResponse(BaseModel):
    """Refresh response containing the fully rotated token pair."""
    access_token: str
    refresh_token: str
    access_expires_at: int
    refresh_expires_at: int


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


__all__ = [
    "TokenPair",
    "TokenRefreshResponse",
    "RefreshRequest",
    "LogoutRequest",
]
