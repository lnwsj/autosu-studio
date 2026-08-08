"""Authentication service.

Public API re-exported here for backward compatibility:
- ``AuthError`` — raised on auth failures
- ``register`` / ``login`` / ``refresh`` / ``logout`` — token lifecycle
- ``create_guest_user`` / ``guest_or_existing`` — anonymous flow
- ``change_password`` / ``update_profile`` — user self-service
- ``list_users`` / ``set_user_role`` / ``set_user_status`` / ``count_users`` — admin
- ``UserPublic`` — public-facing user type

Modules:
- ``core`` — register/login/refresh/logout/guest + AuthError
- ``user_admin`` — list/role/status/count + change_password/update_profile
"""
from .core import (
    AuthError,
    UserPublic,
    create_guest_user,
    guest_or_existing,
    login,
    logout,
    refresh,
    register,
)
from .user_admin import (
    change_password,
    count_users,
    list_users,
    set_user_role,
    set_user_status,
    update_profile,
)

__all__ = [
    # types
    "AuthError",
    "UserPublic",
    # auth flow
    "register",
    "login",
    "refresh",
    "logout",
    "create_guest_user",
    "guest_or_existing",
    # self-service
    "change_password",
    "update_profile",
    # admin
    "list_users",
    "set_user_role",
    "set_user_status",
    "count_users",
]
