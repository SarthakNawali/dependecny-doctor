"""User authentication, OAuth callback, session, and permission services."""

from cloud.auth.callback import CallbackResult, GitHubOAuthService, OAuthError
from cloud.auth.permissions import PermissionService, SESSION_COOKIE_NAME, extract_session_id
from cloud.auth.sessions import (
    HandoffExchangeError,
    PublicSessionInfo,
    SessionError,
    SessionExpiredError,
    SessionManager,
    SessionNotFoundError,
    UserSession,
)

__all__ = [
    "CallbackResult",
    "GitHubOAuthService",
    "HandoffExchangeError",
    "OAuthError",
    "PermissionService",
    "PublicSessionInfo",
    "SESSION_COOKIE_NAME",
    "SessionError",
    "SessionExpiredError",
    "SessionManager",
    "SessionNotFoundError",
    "UserSession",
    "extract_session_id",
]
