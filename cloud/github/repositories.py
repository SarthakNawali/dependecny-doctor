"""GitHub repository retrieval service."""

from __future__ import annotations

from collections import deque
from typing import Any

from cloud.github.exceptions import (
    GitHubInstallationError,
    GitHubPermissionError,
    GitHubValidationError,
)
from cloud.github.github_api import GitHubAPIClient
from cloud.github.installation import InstallationService, normalize_repository
from cloud.github.models import BranchInfo, RepositoryInfo, RepositoryTree, TreeEntry
from cloud.github.token_manager import InstallationTokenManager
from cloud.utils.logger import get_logger
from cloud.utils.security import sanitize_repo_path, validate_github_identifier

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

    async def get_commit_tree_sha(
        self,
        owner: str,
        repo: str,
        commit_sha: str,
        *,
        token: str,
    ) -> str:
        """Resolve the Git tree SHA associated with an immutable commit SHA."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        raw = await self._api_client.get(
            f"/repos/{clean_owner}/{clean_repo}/git/commits/{commit_sha}",
            token=token,
        )
        tree_sha = ((raw.get("tree") or {}).get("sha")) if isinstance(raw, dict) else None
        if not tree_sha:
            raise GitHubValidationError(
                f"GitHub commit '{commit_sha}' did not return a valid tree SHA."
            )
        return str(tree_sha)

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
        if not isinstance(raw, dict):
            raise GitHubValidationError("GitHub returned an invalid Git tree payload.")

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

    @staticmethod
    def _partition_subtree_entries(
        entries: list[TreeEntry],
        *,
        prefix: str,
        excluded_dirs: frozenset[str],
        remaining_capacity: int,
    ) -> tuple[list[TreeEntry], list[tuple[str, str]], bool]:
        """Split non-recursive tree entries into collected blobs and queued subtrees."""
        blobs: list[TreeEntry] = []
        subtrees: list[tuple[str, str]] = []
        hit_capacity = False

        for entry in entries:
            full_path = f"{prefix}/{entry.path}" if prefix else entry.path
            try:
                safe_path = sanitize_repo_path(full_path)
            except ValueError:
                continue

            if entry.type == "tree":
                leaf_name = safe_path.rsplit("/", 1)[-1].lower()
                if leaf_name not in excluded_dirs:
                    subtrees.append((safe_path, entry.sha))
                continue

            blobs.append(
                TreeEntry(
                    path=safe_path,
                    mode=entry.mode,
                    type=entry.type,
                    sha=entry.sha,
                    size=entry.size,
                )
            )
            if len(blobs) >= remaining_capacity:
                hit_capacity = True
                break

        return blobs, subtrees, hit_capacity

    async def _bfs_tree_fallback(
        self,
        owner: str,
        repo: str,
        root_tree: RepositoryTree,
        *,
        tree_sha: str,
        token: str,
        excluded_dirs: frozenset[str],
        max_entries: int,
        max_dir_requests: int,
    ) -> RepositoryTree:
        """Traverse non-excluded directories via bounded BFS after recursive truncation."""
        collected, initial_subtrees, hit_capacity = self._partition_subtree_entries(
            root_tree.entries,
            prefix="",
            excluded_dirs=excluded_dirs,
            remaining_capacity=max_entries,
        )
        queue: deque[tuple[str, str]] = deque(initial_subtrees)
        dir_requests = 0
        bfs_truncated = hit_capacity

        while queue and not bfs_truncated:
            if dir_requests >= max_dir_requests:
                bfs_truncated = True
                break
            prefix, dir_sha = queue.popleft()
            dir_requests += 1

            sub_tree = await self.get_tree(
                owner,
                repo,
                dir_sha,
                token=token,
                recursive=False,
            )
            if sub_tree.truncated:
                bfs_truncated = True

            blobs, child_trees, hit_capacity = self._partition_subtree_entries(
                sub_tree.entries,
                prefix=prefix,
                excluded_dirs=excluded_dirs,
                remaining_capacity=max_entries - len(collected),
            )
            collected.extend(blobs)
            queue.extend(child_trees)
            if hit_capacity:
                bfs_truncated = True

        return RepositoryTree(
            sha=tree_sha,
            truncated=bfs_truncated or bool(queue),
            entries=collected[:max_entries],
        )

    async def get_tree_bounded(
        self,
        owner: str,
        repo: str,
        commit_or_tree_sha: str,
        *,
        token: str,
        excluded_dirs: frozenset[str] = frozenset(),
        max_entries: int = 20000,
        max_dir_requests: int = 200,
    ) -> RepositoryTree:
        """Retrieve a repository tree with bounded non-recursive fallback if recursive truncates."""
        tree = await self.get_tree(
            owner,
            repo,
            commit_or_tree_sha,
            token=token,
            recursive=True,
        )
        if not tree.truncated:
            entries = tree.entries[:max_entries]
            return RepositoryTree(
                sha=tree.sha,
                truncated=len(tree.entries) > max_entries,
                entries=entries,
            )

        root_tree = await self.get_tree(
            owner,
            repo,
            commit_or_tree_sha,
            token=token,
            recursive=False,
        )
        if root_tree.truncated or not root_tree.entries:
            merged_entries = tree.entries or root_tree.entries
            return RepositoryTree(
                sha=tree.sha,
                truncated=True,
                entries=merged_entries[:max_entries],
            )

        return await self._bfs_tree_fallback(
            owner,
            repo,
            root_tree,
            tree_sha=tree.sha,
            token=token,
            excluded_dirs=excluded_dirs,
            max_entries=max_entries,
            max_dir_requests=max_dir_requests,
        )
