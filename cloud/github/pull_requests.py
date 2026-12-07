"""GitHub pull request retrieval and normalization service."""

from __future__ import annotations

from typing import Any

from cloud.github.exceptions import GitHubError, GitHubNotFoundError
from cloud.github.github_api import GitHubAPIClient
from cloud.github.models import (
    ChangedFileInfo,
    PullRequestCommit,
    PullRequestCommitsResult,
    PullRequestFilesResult,
    PullRequestInfo,
)
from cloud.utils.logger import get_logger
from cloud.utils.security import sanitize_repo_path, validate_github_identifier

logger = get_logger(__name__)

_ALLOWED_PR_STATES = frozenset({"open", "closed", "all"})
_GITHUB_MAX_PR_FILES = 3000
_GITHUB_MAX_PR_COMMITS = 250


def _normalize_file_status(raw_status: str | None) -> str:
    status = (raw_status or "modified").lower()
    if status == "removed":
        return "deleted"
    return status


def _normalize_pull_request(
    raw: dict[str, Any],
    *,
    merge_base_sha: str | None = None,
    warnings: list[str] | None = None,
) -> PullRequestInfo:
    base = raw.get("base") or {}
    head = raw.get("head") or {}
    base_repo = base.get("repo") or {}
    head_repo = head.get("repo") or {}
    user = raw.get("user") or {}

    base_repo_full = base_repo.get("full_name")
    head_repo_full = head_repo.get("full_name") if head_repo else None
    is_fork = bool(
        head_repo is None
        or not head_repo
        or (base_repo_full and head_repo_full and base_repo_full.lower() != head_repo_full.lower())
    )

    return PullRequestInfo(
        number=int(raw["number"]),
        title=str(raw.get("title") or ""),
        state=str(raw.get("state") or "open"),
        merged=bool(raw.get("merged", False) or raw.get("merged_at")),
        draft=bool(raw.get("draft", False)),
        author_login=user.get("login"),
        base_ref=str(base.get("ref") or ""),
        base_sha=str(base.get("sha") or ""),
        head_ref=str(head.get("ref") or ""),
        head_sha=str(head.get("sha") or ""),
        merge_base_sha=merge_base_sha,
        is_fork=is_fork,
        head_repo_full_name=head_repo_full,
        base_repo_full_name=base_repo_full,
        commits_count=raw.get("commits"),
        changed_files_count=raw.get("changed_files"),
        html_url=raw.get("html_url"),
        created_at=raw.get("created_at"),
        updated_at=raw.get("updated_at"),
        warnings=list(warnings or []),
    )


class PullRequestService:
    """Retrieves pull request metadata, changed files, commits, and merge-base SHAs."""

    def __init__(self, *, api_client: GitHubAPIClient) -> None:
        self._api_client = api_client

    async def list_pull_requests(
        self,
        owner: str,
        repo: str,
        *,
        token: str,
        state: str = "open",
        max_pages: int = 10,
    ) -> tuple[list[PullRequestInfo], list[str]]:
        """List pull requests for a repository filtered by state ('open', 'closed', 'all')."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        normalized_state = state.lower().strip()
        if normalized_state not in _ALLOWED_PR_STATES:
            raise ValueError("Pull request state must be one of: open, closed, all.")

        page_result = await self._api_client.paginate(
            f"/repos/{clean_owner}/{clean_repo}/pulls",
            token=token,
            params={"state": normalized_state, "sort": "updated", "direction": "desc"},
            max_pages=max_pages,
        )
        pulls = [
            _normalize_pull_request(item)
            for item in page_result.items
            if isinstance(item, dict) and item.get("number") is not None
        ]
        return pulls, list(page_result.warnings)

    async def get_pull_request(
        self,
        owner: str,
        repo: str,
        pull_number: int,
        *,
        token: str,
        resolve_merge_base: bool = True,
    ) -> PullRequestInfo:
        """Retrieve metadata for a pull request and optionally resolve its merge-base SHA."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        if pull_number <= 0:
            raise ValueError("pull_number must be a positive integer.")

        raw = await self._api_client.get(
            f"/repos/{clean_owner}/{clean_repo}/pulls/{pull_number}",
            token=token,
        )
        warnings: list[str] = []
        base_sha = str((raw.get("base") or {}).get("sha") or "")
        head_sha = str((raw.get("head") or {}).get("sha") or "")
        merge_base_sha: str | None = None

        if resolve_merge_base and base_sha and head_sha:
            try:
                compare_data = await self._api_client.get(
                    f"/repos/{clean_owner}/{clean_repo}/compare/{base_sha}...{head_sha}",
                    token=token,
                )
                merge_base_commit = compare_data.get("merge_base_commit") or {}
                merge_base_sha = merge_base_commit.get("sha")
                if not merge_base_sha:
                    warnings.append(
                        "GitHub compare endpoint did not return a merge-base SHA; "
                        "falling back to target branch base SHA."
                    )
            except GitHubNotFoundError:
                warnings.append(
                    "Unable to resolve merge-base via compare endpoint (commit or fork may be unavailable); "
                    "falling back to target branch base SHA."
                )
            except GitHubError as exc:
                warnings.append(
                    f"Compare endpoint failed while resolving merge-base ({exc.message}); "
                    "falling back to target branch base SHA."
                )

        return _normalize_pull_request(
            raw,
            merge_base_sha=merge_base_sha,
            warnings=warnings,
        )

    async def list_pull_request_files(
        self,
        owner: str,
        repo: str,
        pull_number: int,
        *,
        token: str,
        expected_changed_files: int | None = None,
        max_pages: int = 30,
    ) -> PullRequestFilesResult:
        """Retrieve changed files and available patches for a pull request."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        if pull_number <= 0:
            raise ValueError("pull_number must be a positive integer.")

        page_result = await self._api_client.paginate(
            f"/repos/{clean_owner}/{clean_repo}/pulls/{pull_number}/files",
            token=token,
            max_pages=max_pages,
        )

        files: list[ChangedFileInfo] = []
        warnings = list(page_result.warnings)
        truncated = page_result.truncated

        for item in page_result.items:
            if not isinstance(item, dict) or not item.get("filename"):
                continue
            status = _normalize_file_status(item.get("status"))
            raw_patch = item.get("patch")
            patch_available = raw_patch is not None
            if status in {"added", "modified", "renamed"} and not patch_available:
                warnings.append(
                    f"Diff patch omitted or truncated by GitHub for '{item['filename']}'."
                )

            previous_path = item.get("previous_filename")
            files.append(
                ChangedFileInfo(
                    path=sanitize_repo_path(str(item["filename"])),
                    previous_path=sanitize_repo_path(str(previous_path)) if previous_path else None,
                    status=status,
                    additions=int(item.get("additions") or 0),
                    deletions=int(item.get("deletions") or 0),
                    changes=int(item.get("changes") or 0),
                    patch=raw_patch,
                    sha=item.get("sha"),
                    patch_available=patch_available,
                )
            )

        if len(files) >= _GITHUB_MAX_PR_FILES:
            truncated = True
            warnings.append(
                f"GitHub pull request files API limit ({_GITHUB_MAX_PR_FILES} files) reached; "
                "changed files list may be incomplete."
            )
        elif expected_changed_files is not None and len(files) < expected_changed_files:
            truncated = True
            warnings.append(
                f"Expected {expected_changed_files} changed files, but GitHub returned {len(files)}."
            )

        return PullRequestFilesResult(
            files=files,
            truncated=truncated,
            warnings=warnings,
        )

    async def list_pull_request_commits(
        self,
        owner: str,
        repo: str,
        pull_number: int,
        *,
        token: str,
        expected_commits: int | None = None,
        max_pages: int = 10,
    ) -> PullRequestCommitsResult:
        """Retrieve commits in a pull request."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        if pull_number <= 0:
            raise ValueError("pull_number must be a positive integer.")

        page_result = await self._api_client.paginate(
            f"/repos/{clean_owner}/{clean_repo}/pulls/{pull_number}/commits",
            token=token,
            max_pages=max_pages,
        )

        commits: list[PullRequestCommit] = []
        warnings = list(page_result.warnings)
        truncated = page_result.truncated

        for item in page_result.items:
            if not isinstance(item, dict) or not item.get("sha"):
                continue
            commit_obj = item.get("commit") or {}
            author_meta = commit_obj.get("author") or {}
            author_user = item.get("author") or {}
            commits.append(
                PullRequestCommit(
                    sha=str(item["sha"]),
                    message=str(commit_obj.get("message") or ""),
                    author_name=author_meta.get("name"),
                    author_login=author_user.get("login"),
                    authored_at=author_meta.get("date"),
                    html_url=item.get("html_url"),
                )
            )

        if len(commits) >= _GITHUB_MAX_PR_COMMITS:
            truncated = True
            warnings.append(
                f"GitHub pull request commits API limit ({_GITHUB_MAX_PR_COMMITS} commits) reached."
            )
        elif expected_commits is not None and len(commits) < expected_commits:
            truncated = True
            warnings.append(
                f"Expected {expected_commits} commits, but GitHub returned {len(commits)}."
            )

        return PullRequestCommitsResult(
            commits=commits,
            truncated=truncated,
            warnings=warnings,
        )
