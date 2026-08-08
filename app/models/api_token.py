"""Pydantic models for API tokens (personal access tokens)."""
from __future__ import annotations

from pydantic import BaseModel, Field


class ApiTokenCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80, description="Friendly label")


class ApiTokenOut(BaseModel):
    """Token metadata — never includes the plaintext."""
    id: int
    name: str
    token_prefix: str
    created_at: str
    last_used_at: str = ""


class ApiTokenCreated(BaseModel):
    """Returned ONCE at creation — includes plaintext token."""
    id: int
    name: str
    token_prefix: str
    token: str
    created_at: str
