"""Application service container and FastAPI dependency providers."""

from __future__ import annotations

from dataclasses import dataclass

import httpx
from fastapi import Cookie, Depends, Header, Request

from cloud.auth.callback import GitHubOAuthService
from cloud.auth.permissions import PermissionService, SESSION_COOKIE_NAME, extract_session_id
from cloud.auth.sessions import SessionManager, UserSession
from cloud.config import Settings, get_settings
from cloud.github.github_api import GitHubAPIClient
from cloud.github.github_auth import GitHubAppAuth
from cloud.github.installation import InstallationService
from cloud.github.pull_requests import PullRequestService
from cloud.github.repositories import RepositoryService
from cloud.github.repository_fetcher import RepositoryFetcher
from cloud.github.snapshot_validator import SnapshotValidator
from cloud.github.token_manager import InstallationTokenManager
from cloud.services.analysis_adapter import AnalysisAdapter


@dataclass(slots=True)
class ServiceContainer:
    """Holds shared long-lived services initialized during FastAPI lifespan."""

    settings: Settings
    api_client: GitHubAPIClient
    app_auth: GitHubAppAuth
    token_manager: InstallationTokenManager
    installation_service: InstallationService
    repository_service: RepositoryService
    pull_request_service: PullRequestService
    repository_fetcher: RepositoryFetcher
    snapshot_validator: SnapshotValidator
    analysis_adapter: AnalysisAdapter
    session_manager: SessionManager
    oauth_service: GitHubOAuthService
    permission_service: PermissionService

    @classmethod
    def create(
        cls,
        *,
        settings: Settings | None = None,
        api_transport: httpx.AsyncBaseTransport | None = None,
        oauth_transport: httpx.AsyncBaseTransport | None = None,
        engine_transport: httpx.AsyncBaseTransport | None = None,
    ) -> ServiceContainer:
        cfg = settings or get_settings()
        api_client = GitHubAPIClient(settings=cfg, transport=api_transport)
        app_auth = GitHubAppAuth(settings=cfg)
        token_manager = InstallationTokenManager(app_auth=app_auth, api_client=api_client)
        installation_service = InstallationService(api_client=api_client, app_auth=app_auth)
        repository_service = RepositoryService(
            api_client=api_client,
            installation_service=installation_service,
            token_manager=token_manager,
        )
        pull_request_service = PullRequestService(api_client=api_client)
        snapshot_validator = SnapshotValidator(settings=cfg)
        repository_fetcher = RepositoryFetcher(
            api_client=api_client,
            installation_service=installation_service,
            token_manager=token_manager,
            repository_service=repository_service,
            pull_request_service=pull_request_service,
            settings=cfg,
            snapshot_validator=snapshot_validator,
        )
        analysis_adapter = AnalysisAdapter(
            settings=cfg,
            validator=snapshot_validator,
            transport=engine_transport,
            use_in_process=cfg.ANALYSIS_IN_PROCESS,
        )
        session_manager = SessionManager(session_expiry_minutes=cfg.SESSION_EXPIRY_MINUTES)
        oauth_service = GitHubOAuthService(
            settings=cfg,
            api_client=api_client,
            session_manager=session_manager,
            oauth_transport=oauth_transport,
        )
        permission_service = PermissionService(
            session_manager=session_manager,
            oauth_service=oauth_service,
            installation_service=installation_service,
            repository_service=repository_service,
        )
        return cls(
            settings=cfg,
            api_client=api_client,
            app_auth=app_auth,
            token_manager=token_manager,
            installation_service=installation_service,
            repository_service=repository_service,
            pull_request_service=pull_request_service,
            repository_fetcher=repository_fetcher,
            snapshot_validator=snapshot_validator,
            analysis_adapter=analysis_adapter,
            session_manager=session_manager,
            oauth_service=oauth_service,
            permission_service=permission_service,
        )

    async def close(self) -> None:
        """Close shared HTTPX clients on shutdown."""
        await self.analysis_adapter.close()
        await self.oauth_service.close()
        await self.api_client.close()


def get_services(request: Request) -> ServiceContainer:
    """Retrieve the active ServiceContainer from FastAPI app state."""
    return request.app.state.services


def get_session_id(
    authorization: str | None = Header(default=None),
    dd_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> str | None:
    """Extract session ID from Bearer Authorization header or HttpOnly session cookie."""
    return extract_session_id(
        authorization_header=authorization,
        cookie_session_id=dd_session,
    )


async def get_authenticated_user_session(
    session_id: str | None = Depends(get_session_id),
    services: ServiceContainer = Depends(get_services),
) -> tuple[UserSession, str]:
    """Dependency that enforces authentication and ensures a fresh GitHub user token."""
    return await services.permission_service.authenticate_session(session_id)
