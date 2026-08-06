"""User-related Pydantic schemas."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class UserBase(BaseModel):
    email: EmailStr
    display_name: str = Field(default="", max_length=80)


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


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
    display_name: str | None = Field(default=None, max_length=80)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


__all__ = [
    "UserBase",
    "UserCreate",
    "UserLogin",
    "UserPublic",
    "UserOut",
    "UserUpdate",
    "PasswordChangeRequest",
]
