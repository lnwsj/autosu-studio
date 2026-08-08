"""Auth-related Pydantic models (token pair, refresh, logout)."""
from __future__ import annotations

from pydantic import BaseModel, Field

from .user import UserPublic


class TokenPair(BaseModel):
    """Returned by /register and /login."""

    user: UserPublic
    access_token: str
    refresh_token: str
    access_expires_at: int  # unix seconds
    refresh_expires_at: int  # unix seconds
    token_type: str = "bearer"


class AccessTokenResponse(BaseModel):
    """Returned by /refresh (no need to send user again)."""

    access_token: str
    access_expires_at: int
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)
