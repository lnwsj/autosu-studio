"""Backward-compat shim — use ``app.services.auth`` instead.

This module exists for legacy callers (routers/auth.py) and re-exports the
public API from the new ``app.services.auth`` package.
"""
from .auth import (
    AuthError,
    change_password,
    count_users,
    create_guest_user,
    guest_or_existing,
    list_users,
    login,
    logout,
    refresh,
    register,
    set_user_role,
    set_user_status,
    update_profile,
)

__all__ = [
    "AuthError",
    "change_password",
    "count_users",
    "create_guest_user",
    "guest_or_existing",
    "list_users",
    "login",
    "logout",
    "refresh",
    "register",
    "set_user_role",
    "set_user_status",
    "update_profile",
]
