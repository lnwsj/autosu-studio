"""Pydantic models (request/response schemas) for AutoSu Studio API.

Split by domain: user, auth, job, autosu, api_token.
"""
from .user import PasswordChangeRequest, UserBase, UserCreate, UserLogin, UserOut, UserPublic, UserUpdate
from .auth import LogoutRequest, RefreshRequest, TokenPair, TokenRefreshResponse
from .job import (
    JobCreateResponse,
    JobDeleteResponse,
    JobEvent,
    JobEventsResponse,
    JobListResponse,
    JobMode,
    JobOut,
    JobStatus,
    JobStatusStr,
)
from .autosu import (
    AutoSuRuntime,
    AutoSuSettings,
    AutoSuSettingsResponse,
    AutoSuSettingsUpdate,
    SubtitleTemplate,
)
from .api_token import ApiTokenCreate, ApiTokenCreated, ApiTokenOut
from .webhook import (
    EventType,
    WebhookCreate,
    WebhookCreated,
    WebhookDelivery,
    WebhookOut,
    WebhookUpdate,
)


__all__ = [
    # user
    "PasswordChangeRequest", "UserBase", "UserCreate", "UserLogin", "UserOut", "UserPublic", "UserUpdate",
    # auth
    "LogoutRequest", "RefreshRequest", "TokenPair", "TokenRefreshResponse",
    # job
    "JobCreateResponse", "JobDeleteResponse", "JobEvent",
    "JobEventsResponse", "JobListResponse", "JobMode", "JobOut",
    "JobStatus", "JobStatusStr",
    # autosu
    "AutoSuRuntime", "AutoSuSettings", "AutoSuSettingsResponse",
    "AutoSuSettingsUpdate", "SubtitleTemplate",
    # api_token
    "ApiTokenCreate", "ApiTokenCreated", "ApiTokenOut",
    # webhook
    "EventType", "WebhookCreate", "WebhookCreated", "WebhookDelivery",
    "WebhookOut", "WebhookUpdate",
]
