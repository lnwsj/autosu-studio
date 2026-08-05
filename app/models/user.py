"""User-related Pydantic schemas."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class UserBase(BaseModel):
    email: str
    display_name: str = ""


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    email: str
    password: str


class UserPublic(BaseModel):
    id: int
    email: str
    display_name: str = ""
    role: Literal["user", "admin", "guest"] = "user"
    plan: Literal["free", "pro", "enterprise"] = "free"
    status: Literal["active", "suspended"] = "active"
    created_at: str = ""


class UserOut(UserPublic):
    updated_at: str = ""


class UserUpdate(BaseModel):
    display_name: str | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


__all__ = [
    "UserBase",
    "UserCreate",
    "UserLogin",
    "UserPublic",
    "UserOut",
    "UserUpdate",
]
