"""GitHub repository retrieval service."""

from __future__ import annotations

from typing import Any

from cloud.github.exceptions import GitHubInstallationError, GitHubPermissionError
from cloud.github.github_api import GitHubAPIClient
from cloud.github.installation import InstallationService, normalize_repository
from cloud.github.models import BranchInfo, RepositoryInfo, RepositoryTree, TreeEntry
from cloud.github.token_manager import InstallationTokenManager
from cloud.utils.logger import get_logger
from cloud.utils.security import validate_github_identifier

logger = get_logger(__name__)


class RepositoryService:
    """Retrieves normalized repositories, branches, and Git trees from GitHub."""

    def __init__(
        self,
        *,
        api_client: GitHubAPIClient,
        installation_service: InstallationService,
        token_manager: InstallationTokenManager | None = None,
    ) -> None:
        self._api_client = api_client
        self._installation_service = installation_service
        self._token_manager = token_manager

    async def list_repositories(
        self,
        *,
        user_token: str,
        installation_id: int | None = None,
    ) -> tuple[list[RepositoryInfo], list[str]]:
        """List repositories accessible to the user across one or all installations."""
        if installation_id is not None:
            return await self._installation_service.list_user_installation_repositories(
                installation_id,
                user_token=user_token,
            )

        installations, warnings = await self._installation_service.list_user_installations(user_token)
        seen_ids: set[int] = set()
        repositories: list[RepositoryInfo] = []

        for installation in installations:
            if installation.is_suspended:
                warnings.append(
                    f"Skipped suspended installation {installation.id} ({installation.account.login})."
                )
                continue
            try:
                page_result = await self._api_client.paginate(
                    f"/user/installations/{installation.id}/repositories",
                    token=user_token,
                    items_key="repositories",
                    max_pages=30,
                )
            except GitHubPermissionError:
                warnings.append(
                    f"Unable to list repositories for installation {installation.id}."
                )
                continue

            warnings.extend(page_result.warnings)
            for item in page_result.items:
                if not isinstance(item, dict):
                    continue
                repo_info = normalize_repository(item)
                if repo_info.id not in seen_ids:
                    seen_ids.add(repo_info.id)
                    repositories.append(repo_info)

        return repositories, warnings

    async def list_installation_repositories_with_app_token(
        self,
        installation_id: int,
        *,
        user_token: str,
    ) -> tuple[list[RepositoryInfo], list[str]]:
        """Verify user access to installation, then list repos via GET /installation/repositories."""
        await self._installation_service.verify_user_installation_access(
            installation_id,
            user_token=user_token,
        )
        if self._token_manager is None:
            raise GitHubInstallationError("InstallationTokenManager is not configured.")

        inst_token = await self._token_manager.get_token(installation_id)
        page_result = await self._api_client.paginate(
            "/installation/repositories",
            token=inst_token,
            items_key="repositories",
            max_pages=30,
        )
        # Filter to repositories the user is also authorized to see.
        user_repos, user_warnings = await self._installation_service.list_user_installation_repositories(
            installation_id,
            user_token=user_token,
        )
        allowed_ids = {r.id for r in user_repos}
        repos = [
            normalize_repository(item)
            for item in page_result.items
            if isinstance(item, dict) and int(item["id"]) in allowed_ids
        ]
        return repos, list(page_result.warnings) + user_warnings

    async def get_repository(
        self,
        owner: str,
        repo: str,
        *,
        user_token: str,
        installation_id: int | None = None,
    ) -> RepositoryInfo:
        """Retrieve normalized metadata for a single authorized repository."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")

        if installation_id is not None:
            await self._installation_service.verify_repository_access(
                installation_id,
                clean_owner,
                clean_repo,
                user_token=user_token,
            )
            token = (
                await self._token_manager.get_token(installation_id)
                if self._token_manager is not None
                else user_token
            )
        else:
            token = user_token

        raw = await self._api_client.get(
            f"/repos/{clean_owner}/{clean_repo}",
            token=token,
        )
        return normalize_repository(raw)

    async def list_branches(
        self,
        owner: str,
        repo: str,
        *,
        user_token: str,
        installation_id: int | None = None,
        max_pages: int = 20,
    ) -> tuple[list[BranchInfo], list[str]]:
        """List branches for an authorized repository."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")

        if installation_id is not None:
            await self._installation_service.verify_repository_access(
                installation_id,
                clean_owner,
                clean_repo,
                user_token=user_token,
            )
            token = (
                await self._token_manager.get_token(installation_id)
                if self._token_manager is not None
                else user_token
            )
        else:
            token = user_token

        page_result = await self._api_client.paginate(
            f"/repos/{clean_owner}/{clean_repo}/branches",
            token=token,
            max_pages=max_pages,
        )
        branches = [
            BranchInfo(
                name=str(item["name"]),
                commit_sha=str((item.get("commit") or {}).get("sha") or ""),
                protected=bool(item.get("protected", False)),
            )
            for item in page_result.items
            if isinstance(item, dict) and item.get("name")
        ]
        return branches, list(page_result.warnings)

    async def get_default_branch(
        self,
        owner: str,
        repo: str,
        *,
        user_token: str,
        installation_id: int | None = None,
    ) -> str:
        """Return the repository's default branch name."""
        repository = await self.get_repository(
            owner,
            repo,
            user_token=user_token,
            installation_id=installation_id,
        )
        return repository.default_branch

    async def get_tree(
        self,
        owner: str,
        repo: str,
        tree_sha: str,
        *,
        token: str,
        recursive: bool = True,
    ) -> RepositoryTree:
        """Retrieve a Git tree by commit/tree SHA."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        params: dict[str, Any] = {"recursive": "1"} if recursive else {}

        raw = await self._api_client.get(
            f"/repos/{clean_owner}/{clean_repo}/git/trees/{tree_sha}",
            token=token,
            params=params or None,
        )
        entries = [
            TreeEntry(
                path=str(entry["path"]),
                mode=str(entry.get("mode") or "100644"),
                type=str(entry.get("type") or "blob"),
                sha=str(entry["sha"]),
                size=entry.get("size"),
            )
            for entry in (raw.get("tree") or [])
            if isinstance(entry, dict) and entry.get("path") and entry.get("sha")
        ]
        return RepositoryTree(
            sha=str(raw.get("sha") or tree_sha),
            truncated=bool(raw.get("truncated", False)),
            entries=entries,
        )
