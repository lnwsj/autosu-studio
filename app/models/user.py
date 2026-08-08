"""User-related Pydantic models."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

# Allow email without EmailStr dependency on dns resolution — keep it simple.
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_email(value: str) -> str:
    text = (value or "").strip()
    if not text or not EMAIL_RE.match(text):
        raise ValueError("invalid email format")
    return text.lower()


class UserCreate(BaseModel):
    email: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=80)

    @field_validator("email")
    @classmethod
    def _norm_email(cls, v: str) -> str:
        return _validate_email(v)


class UserLogin(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _norm_email(cls, v: str) -> str:
        return _validate_email(v)


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class UserPublic(BaseModel):
    """Public-facing user (no password hash)."""

    id: int
    email: str
    display_name: str
    role: Literal["user", "admin", "guest"]
    plan: Literal["free", "pro"]
    status: Literal["active", "suspended"]
    created_at: str


class UserOut(UserPublic):
    """User response with public + extra fields (timestamps, etc.)."""

    updated_at: str
