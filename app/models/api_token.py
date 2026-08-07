"""Personal Access Token (PAT) schemas."""
from __future__ import annotations

from pydantic import BaseModel, Field


class ApiTokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class ApiTokenOut(BaseModel):
    """Safe view — never includes the plaintext token."""
    id: int
    name: str
    token_prefix: str
    created_at: str
    last_used_at: str = ""


class ApiTokenCreated(ApiTokenOut):
    """Returned exactly once at creation — includes the plaintext token.

    After this response, the plaintext is gone from the server.
    """
    token: str


__all__ = [
    "ApiTokenCreate",
    "ApiTokenOut",
    "ApiTokenCreated",
]
