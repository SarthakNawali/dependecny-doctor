"""GitHub App installation management and access verification."""

from __future__ import annotations

from typing import Any

from cloud.github.exceptions import (
    GitHubInstallationError,
    GitHubNotFoundError,
    GitHubPermissionError,
)
from cloud.github.github_api import GitHubAPIClient
from cloud.github.github_auth import GitHubAppAuth
from cloud.github.models import InstallationAccount, InstallationInfo, RepositoryInfo
from cloud.utils.logger import get_logger
from cloud.utils.security import validate_github_identifier

logger = get_logger(__name__)


def normalize_repository(raw: dict[str, Any]) -> RepositoryInfo:
    """Convert a raw GitHub repository JSON object into a normalized RepositoryInfo."""
    owner_obj = raw.get("owner") or {}
    owner_login = str(owner_obj.get("login") or "")
    name = str(raw.get("name") or "")
    full_name = str(raw.get("full_name") or f"{owner_login}/{name}")
    return RepositoryInfo(
        id=int(raw["id"]),
        name=name,
        full_name=full_name,
        owner=owner_login,
        private=bool(raw.get("private", False)),
        default_branch=str(raw.get("default_branch") or "main"),
        description=raw.get("description"),
        language=raw.get("language"),
        html_url=str(raw.get("html_url") or f"https://github.com/{full_name}"),
        size_kb=raw.get("size"),
        archived=bool(raw.get("archived", False)),
    )


def normalize_installation(raw: dict[str, Any]) -> InstallationInfo:
    """Convert a raw GitHub installation JSON object into a normalized InstallationInfo."""
    account_raw = raw.get("account") or {}
    suspended_at = raw.get("suspended_at")
    permissions_raw = raw.get("permissions")
    permissions = (
        {str(k): str(v) for k, v in permissions_raw.items()}
        if isinstance(permissions_raw, dict)
        else {}
    )
    return InstallationInfo(
        id=int(raw["id"]),
        app_id=raw.get("app_id"),
        target_type=str(raw.get("target_type") or account_raw.get("type") or "User"),
        account=InstallationAccount(
            id=int(account_raw["id"]),
            login=str(account_raw.get("login") or ""),
            type=str(account_raw.get("type") or "User"),
            avatar_url=account_raw.get("avatar_url"),
            html_url=account_raw.get("html_url"),
        ),
        repository_selection=str(raw.get("repository_selection") or "selected"),
        permissions=permissions,
        suspended_at=suspended_at,
        is_suspended=bool(suspended_at),
        html_url=raw.get("html_url"),
    )


class InstallationService:
    """Manages GitHub App installations and verifies user-level access."""

    def __init__(
        self,
        *,
        api_client: GitHubAPIClient,
        app_auth: GitHubAppAuth | None = None,
    ) -> None:
        self._api_client = api_client
        self._app_auth = app_auth

    async def list_user_installations(
        self,
        user_token: str,
        *,
        max_pages: int = 20,
    ) -> tuple[list[InstallationInfo], list[str]]:
        """List GitHub App installations accessible to the authenticated user."""
        page_result = await self._api_client.paginate(
            "/user/installations",
            token=user_token,
            items_key="installations",
            max_pages=max_pages,
        )
        installations = [
            normalize_installation(item)
            for item in page_result.items
            if isinstance(item, dict)
        ]
        return installations, list(page_result.warnings)

    async def get_app_installation_metadata(self, installation_id: int) -> InstallationInfo:
        """Fetch installation metadata directly using GitHub App JWT authentication."""
        if installation_id <= 0:
            raise ValueError("installation_id must be a positive integer.")
        if self._app_auth is None:
            raise GitHubInstallationError("GitHubAppAuth is required to inspect app installations.")

        jwt_token = self._app_auth.generate_jwt()
        try:
            raw = await self._api_client.get(
                f"/app/installations/{installation_id}",
                token=jwt_token,
            )
        except GitHubNotFoundError as exc:
            raise GitHubInstallationError(
                f"GitHub App installation {installation_id} was not found or was uninstalled.",
                status_code=404,
            ) from exc

        return normalize_installation(raw)

    async def verify_user_installation_access(
        self,
        installation_id: int,
        *,
        user_token: str,
    ) -> InstallationInfo:
        """Verify that the authenticated user has active access to the given installation."""
        if installation_id <= 0:
            raise ValueError("installation_id must be a positive integer.")

        installations, _ = await self.list_user_installations(user_token)
        for installation in installations:
            if installation.id == installation_id:
                if installation.is_suspended:
                    raise GitHubInstallationError(
                        f"GitHub App installation {installation_id} is currently suspended.",
                        status_code=403,
                    )
                return installation

        raise GitHubPermissionError(
            f"Authenticated user does not have access to GitHub installation {installation_id}.",
            status_code=403,
        )

    async def list_user_installation_repositories(
        self,
        installation_id: int,
        *,
        user_token: str,
        max_pages: int = 30,
    ) -> tuple[list[RepositoryInfo], list[str]]:
        """List repositories in an installation that the authenticated user can access."""
        await self.verify_user_installation_access(installation_id, user_token=user_token)
        page_result = await self._api_client.paginate(
            f"/user/installations/{installation_id}/repositories",
            token=user_token,
            items_key="repositories",
            max_pages=max_pages,
        )
        repos = [
            normalize_repository(item)
            for item in page_result.items
            if isinstance(item, dict)
        ]
        return repos, list(page_result.warnings)

    async def verify_repository_access(
        self,
        installation_id: int,
        owner: str,
        repo: str,
        *,
        user_token: str,
    ) -> RepositoryInfo:
        """Verify both installation access and user permission for owner/repo."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        target_full_name = f"{clean_owner}/{clean_repo}".lower()

        repos, _ = await self.list_user_installation_repositories(
            installation_id,
            user_token=user_token,
        )
        for repository in repos:
            if repository.full_name.lower() == target_full_name:
                return repository

        raise GitHubPermissionError(
            f"Repository '{clean_owner}/{clean_repo}' is not authorized for this user and "
            f"installation {installation_id}.",
            status_code=403,
        )

    async def resolve_repository_installation(
        self,
        owner: str,
        repo: str,
        *,
        user_token: str,
    ) -> tuple[int, RepositoryInfo]:
        """Find an active installation authorized for both the user and owner/repo."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        target_full_name = f"{clean_owner}/{clean_repo}".lower()

        installations, _ = await self.list_user_installations(user_token)
        suspended_match = False

        for installation in installations:
            if installation.is_suspended:
                suspended_match = True
                continue
            try:
                page_result = await self._api_client.paginate(
                    f"/user/installations/{installation.id}/repositories",
                    token=user_token,
                    items_key="repositories",
                    max_pages=30,
                )
            except GitHubPermissionError:
                continue

            for item in page_result.items:
                if not isinstance(item, dict):
                    continue
                repository = normalize_repository(item)
                if repository.full_name.lower() == target_full_name:
                    return installation.id, repository

        if suspended_match:
            raise GitHubInstallationError(
                f"GitHub App installation for '{clean_owner}/{clean_repo}' may be suspended or inactive.",
                status_code=403,
            )

        raise GitHubPermissionError(
            f"No active GitHub App installation grants user access to '{clean_owner}/{clean_repo}'.",
            status_code=403,
        )
