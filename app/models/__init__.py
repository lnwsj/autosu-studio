"""Pydantic models (request/response schemas) for AutoSu Studio API.

Split by domain: user, auth, job, autosu, api_token.
"""
from .user import UserBase, UserCreate, UserLogin, UserOut, UserPublic, UserUpdate
from .auth import AccessTokenResponse, LogoutRequest, RefreshRequest, TokenPair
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
    "UserBase", "UserCreate", "UserLogin", "UserOut", "UserPublic", "UserUpdate",
    # auth
    "AccessTokenResponse", "LogoutRequest", "RefreshRequest", "TokenPair",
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