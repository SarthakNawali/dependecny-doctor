"""Authentication and authorization verification helpers for FastAPI endpoints."""

from __future__ import annotations

from cloud.auth.callback import GitHubOAuthService
from cloud.auth.sessions import SessionManager, UserSession
from cloud.github.installation import InstallationService
from cloud.github.models import InstallationInfo, RepositoryInfo
from cloud.github.repositories import RepositoryService
from cloud.utils.security import validate_github_identifier

SESSION_COOKIE_NAME = "dd_session"


def extract_session_id(
    *,
    authorization_header: str | None,
    cookie_session_id: str | None,
) -> str | None:
    """Extract a bearer session token from Authorization header or HttpOnly cookie."""
    if authorization_header:
        parts = authorization_header.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    if cookie_session_id and cookie_session_id.strip():
        return cookie_session_id.strip()
    return None


class PermissionService:
    """Verifies session authentication, installation ownership, and repository access."""

    def __init__(
        self,
        *,
        session_manager: SessionManager,
        oauth_service: GitHubOAuthService,
        installation_service: InstallationService,
        repository_service: RepositoryService,
    ) -> None:
        self._session_manager = session_manager
        self._oauth_service = oauth_service
        self._installation_service = installation_service
        self._repository_service = repository_service

    async def authenticate_session(self, session_id: str | None) -> tuple[UserSession, str]:
        """Validate application session and ensure a fresh GitHub user access token."""
        session = self._session_manager.require_session(session_id)
        user_token = await self._oauth_service.ensure_valid_user_token(session)
        return session, user_token

    async def authorize_installation(
        self,
        session_id: str | None,
        installation_id: int,
    ) -> tuple[UserSession, str, InstallationInfo]:
        """Verify authenticated user has active access to the specified installation."""
        session, user_token = await self.authenticate_session(session_id)
        installation = await self._installation_service.verify_user_installation_access(
            installation_id,
            user_token=user_token,
        )
        return session, user_token, installation

    async def authorize_repository(
        self,
        session_id: str | None,
        owner: str,
        repo: str,
        *,
        installation_id: int | None = None,
    ) -> tuple[UserSession, str, RepositoryInfo]:
        """Verify that the authenticated user is authorized to access owner/repo."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        session, user_token = await self.authenticate_session(session_id)

        if installation_id is not None:
            repository = await self._installation_service.verify_repository_access(
                installation_id,
                clean_owner,
                clean_repo,
                user_token=user_token,
            )
            return session, user_token, repository

        repository = await self._repository_service.get_repository(
            clean_owner,
            clean_repo,
            user_token=user_token,
            installation_id=None,
        )
        return session, user_token, repository
