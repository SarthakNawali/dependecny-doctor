"""GitHub pull request retrieval, normalization, and consistency validation service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from cloud.github.exceptions import (
    GitHubError,
    GitHubNotFoundError,
    GitHubValidationError,
    PullRequestConsistencyError,
)
from cloud.github.github_api import GitHubAPIClient
from cloud.github.models import (
    ChangedFileInfo,
    PullRequestAnalysisChangedFile,
    PullRequestAnalysisHeader,
    PullRequestAnalysisInput,
    PullRequestAnalysisMetadata,
    PullRequestAnalysisSummary,
    PullRequestAuthor,
    PullRequestCommit,
    PullRequestCommitsResult,
    PullRequestDiffResult,
    PullRequestFilesResult,
    PullRequestInfo,
    PullRequestReference,
    PullRequestValidationResult,
)
from cloud.utils.logger import get_logger
from cloud.utils.security import sanitize_repo_path, validate_github_identifier

logger = get_logger(__name__)

_ALLOWED_PR_STATES = frozenset({"open", "closed", "all"})
_ALLOWED_PR_SORTS = frozenset({"created", "updated", "popularity", "long-running"})
_ALLOWED_PR_DIRECTIONS = frozenset({"asc", "desc"})
_GITHUB_MAX_PR_FILES = 3000
_GITHUB_MAX_PR_COMMITS = 250


@dataclass(slots=True)
class _ConsistentPRBundle:
    pr: PullRequestInfo
    files: PullRequestFilesResult
    commits: PullRequestCommitsResult
    references_stable: bool
    warnings: list[str]


def _normalize_file_status(raw_status: str | None) -> str:
    """Normalize 'removed' to 'deleted' while preserving any other GitHub file status safely."""
    status = (raw_status or "modified").lower().strip()
    if status == "removed":
        return "deleted"
    return status or "modified"


def _parse_author(raw_user: dict[str, Any] | None) -> PullRequestAuthor | None:
    if not isinstance(raw_user, dict) or not raw_user.get("login"):
        return None
    return PullRequestAuthor(
        id=raw_user.get("id"),
        login=str(raw_user["login"]),
        avatar_url=raw_user.get("avatar_url"),
        html_url=raw_user.get("html_url"),
        type=raw_user.get("type"),
    )


def _parse_reference(raw_ref: dict[str, Any] | None) -> PullRequestReference:
    ref_dict = raw_ref if isinstance(raw_ref, dict) else {}
    repo_dict = ref_dict.get("repo") if isinstance(ref_dict.get("repo"), dict) else None
    repo_owner_dict = repo_dict.get("owner") if repo_dict and isinstance(repo_dict.get("owner"), dict) else None
    return PullRequestReference(
        ref=str(ref_dict.get("ref") or ""),
        sha=str(ref_dict.get("sha") or ""),
        repo_full_name=repo_dict.get("full_name") if repo_dict else None,
        repo_owner=repo_owner_dict.get("login") if repo_owner_dict else None,
        repo_name=repo_dict.get("name") if repo_dict else None,
        repo_private=repo_dict.get("private") if repo_dict else None,
    )


def _normalize_pull_request(
    raw: dict[str, Any],
    *,
    merge_base_sha: str | None = None,
    merge_base_resolved: bool = False,
    warnings: list[str] | None = None,
) -> PullRequestInfo:
    base_ref_obj = _parse_reference(raw.get("base"))
    head_ref_obj = _parse_reference(raw.get("head"))
    author = _parse_author(raw.get("user"))

    base_repo_full = base_ref_obj.repo_full_name
    head_repo_full = head_ref_obj.repo_full_name
    is_fork = bool(
        head_repo_full is None
        or (base_repo_full and head_repo_full and base_repo_full.lower() != head_repo_full.lower())
    )

    return PullRequestInfo(
        number=int(raw["number"]),
        title=str(raw.get("title") or ""),
        body=raw.get("body"),
        state=str(raw.get("state") or "open"),
        merged=bool(raw.get("merged", False) or raw.get("merged_at")),
        draft=bool(raw.get("draft", False)),
        author=author,
        author_login=author.login if author else None,
        base=base_ref_obj,
        head=head_ref_obj,
        base_ref=base_ref_obj.ref,
        base_sha=base_ref_obj.sha,
        head_ref=head_ref_obj.ref,
        head_sha=head_ref_obj.sha,
        merge_base_sha=merge_base_sha,
        merge_base_resolved=merge_base_resolved,
        is_fork=is_fork,
        head_repo_full_name=head_repo_full,
        base_repo_full_name=base_repo_full,
        commits_count=raw.get("commits"),
        changed_files_count=raw.get("changed_files"),
        additions=raw.get("additions"),
        deletions=raw.get("deletions"),
        html_url=raw.get("html_url"),
        created_at=raw.get("created_at"),
        updated_at=raw.get("updated_at"),
        closed_at=raw.get("closed_at"),
        merged_at=raw.get("merged_at"),
        warnings=list(warnings or []),
    )


class PullRequestService:
    """Retrieves, normalizes, and validates GitHub pull requests, diffs, and commits."""

    def __init__(self, *, api_client: GitHubAPIClient) -> None:
        self._api_client = api_client

    async def list_pull_requests(
        self,
        owner: str,
        repo: str,
        *,
        token: str,
        state: str = "open",
        sort: str = "updated",
        direction: str = "desc",
        max_pages: int = 10,
    ) -> tuple[list[PullRequestInfo], list[str]]:
        """List pull requests for a repository filtered by state ('open', 'closed', 'all')."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")

        normalized_state = state.lower().strip()
        if normalized_state not in _ALLOWED_PR_STATES:
            raise ValueError("Pull request state must be one of: open, closed, all.")

        normalized_sort = sort.lower().strip()
        if normalized_sort not in _ALLOWED_PR_SORTS:
            raise ValueError("Pull request sort must be one of: created, updated, popularity, long-running.")

        normalized_direction = direction.lower().strip()
        if normalized_direction not in _ALLOWED_PR_DIRECTIONS:
            raise ValueError("Pull request direction must be 'asc' or 'desc'.")

        page_result = await self._api_client.paginate(
            f"/repos/{clean_owner}/{clean_repo}/pulls",
            token=token,
            params={
                "state": normalized_state,
                "sort": normalized_sort,
                "direction": normalized_direction,
            },
            max_pages=max_pages,
        )
        pulls = [
            _normalize_pull_request(item)
            for item in page_result.items
            if isinstance(item, dict) and item.get("number") is not None
        ]
        return pulls, list(page_result.warnings)

    async def get_merge_base(
        self,
        owner: str,
        repo: str,
        base_sha: str,
        head_sha: str,
        *,
        token: str,
    ) -> tuple[str | None, bool, list[str]]:
        """Resolve the merge-base commit SHA without substituting base_sha on failure."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        if not base_sha or not head_sha:
            return None, False, ["Cannot resolve merge-base because base or head SHA is missing."]

        warnings: list[str] = []
        try:
            compare_data = await self._api_client.get(
                f"/repos/{clean_owner}/{clean_repo}/compare/{base_sha}...{head_sha}",
                token=token,
            )
            merge_base_commit = (
                compare_data.get("merge_base_commit") if isinstance(compare_data, dict) else None
            ) or {}
            merge_base_sha = merge_base_commit.get("sha")
            if merge_base_sha:
                return str(merge_base_sha), True, warnings
            warnings.append(
                "GitHub compare endpoint did not return a merge-base SHA; merge-base remains unresolved."
            )
        except GitHubNotFoundError:
            warnings.append(
                "Unable to resolve merge-base via compare endpoint (commit or fork may be unavailable); "
                "merge-base remains unresolved."
            )
        except GitHubError as exc:
            warnings.append(
                f"Compare endpoint failed while resolving merge-base ({exc.message}); "
                "merge-base remains unresolved."
            )
        return None, False, warnings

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
        if not isinstance(raw, dict) or raw.get("number") is None:
            raise GitHubValidationError("GitHub returned an incomplete pull request payload.")

        base_repo_full = ((raw.get("base") or {}).get("repo") or {}).get("full_name")
        expected_full_name = f"{clean_owner}/{clean_repo}"
        if base_repo_full and str(base_repo_full).lower() != expected_full_name.lower():
            raise GitHubValidationError(
                f"Pull request #{pull_number} belongs to '{base_repo_full}', not '{expected_full_name}'."
            )

        base_sha = str((raw.get("base") or {}).get("sha") or "")
        head_sha = str((raw.get("head") or {}).get("sha") or "")
        if not base_sha or not head_sha:
            raise GitHubValidationError(
                f"Pull request #{pull_number} is missing required base or head commit SHA."
            )

        merge_base_sha: str | None = None
        merge_base_resolved = False
        warnings: list[str] = []

        if resolve_merge_base:
            merge_base_sha, merge_base_resolved, mb_warnings = await self.get_merge_base(
                clean_owner,
                clean_repo,
                base_sha,
                head_sha,
                token=token,
            )
            warnings.extend(mb_warnings)

        return _normalize_pull_request(
            raw,
            merge_base_sha=merge_base_sha,
            merge_base_resolved=merge_base_resolved,
            warnings=warnings,
        )

    @staticmethod
    def _normalize_changed_file_item(
        item: dict[str, Any],
        *,
        seen_paths: set[str],
        warnings: list[str],
    ) -> tuple[ChangedFileInfo, bool]:
        safe_path = sanitize_repo_path(str(item["filename"]))
        is_duplicate = safe_path in seen_paths
        if is_duplicate:
            warnings.append(f"Duplicate changed-file entry detected for '{safe_path}'.")
        seen_paths.add(safe_path)

        status = _normalize_file_status(item.get("status"))
        raw_patch = item.get("patch")
        patch_available = raw_patch is not None
        if status in {"added", "modified", "renamed"} and not patch_available:
            warnings.append(f"Diff patch omitted or truncated by GitHub for '{safe_path}'.")

        previous_path = item.get("previous_filename")
        return (
            ChangedFileInfo(
                path=safe_path,
                previous_path=sanitize_repo_path(str(previous_path)) if previous_path else None,
                status=status,
                additions=int(item.get("additions") or 0),
                deletions=int(item.get("deletions") or 0),
                changes=int(item.get("changes") or 0),
                patch=raw_patch,
                sha=item.get("sha"),
                patch_available=patch_available,
            ),
            is_duplicate,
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
        seen_paths: set[str] = set()
        duplicate_paths_detected = False

        for item in page_result.items:
            if not isinstance(item, dict) or not item.get("filename"):
                continue
            changed, is_dup = self._normalize_changed_file_item(
                item,
                seen_paths=seen_paths,
                warnings=warnings,
            )
            duplicate_paths_detected = duplicate_paths_detected or is_dup
            files.append(changed)

        if len(files) >= _GITHUB_MAX_PR_FILES:
            truncated = True
            warnings.append(
                f"GitHub pull request files API limit ({_GITHUB_MAX_PR_FILES} files) reached; "
                "changed files list may be incomplete."
            )
        elif expected_changed_files is not None and len(files) != expected_changed_files:
            if len(files) < expected_changed_files:
                truncated = True
            warnings.append(
                f"Expected {expected_changed_files} changed files from PR metadata, "
                f"but GitHub returned {len(files)}."
            )

        return PullRequestFilesResult(
            files=files,
            truncated=truncated,
            duplicate_paths_detected=duplicate_paths_detected,
            warnings=list(dict.fromkeys(warnings)),
        )

    async def get_changed_files(
        self,
        owner: str,
        repo: str,
        pull_number: int,
        *,
        token: str,
        expected_changed_files: int | None = None,
        max_pages: int = 30,
    ) -> PullRequestFilesResult:
        """Alias for list_pull_request_files matching Phase 2 service naming."""
        return await self.list_pull_request_files(
            owner,
            repo,
            pull_number,
            token=token,
            expected_changed_files=expected_changed_files,
            max_pages=max_pages,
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
        elif expected_commits is not None and len(commits) != expected_commits:
            if len(commits) < expected_commits:
                truncated = True
            warnings.append(
                f"Expected {expected_commits} commits from PR metadata, "
                f"but GitHub returned {len(commits)}."
            )

        return PullRequestCommitsResult(
            commits=commits,
            truncated=truncated,
            warnings=list(dict.fromkeys(warnings)),
        )

    async def get_pull_request_commits(
        self,
        owner: str,
        repo: str,
        pull_number: int,
        *,
        token: str,
        expected_commits: int | None = None,
        max_pages: int = 10,
    ) -> PullRequestCommitsResult:
        """Alias for list_pull_request_commits matching Phase 2 service naming."""
        return await self.list_pull_request_commits(
            owner,
            repo,
            pull_number,
            token=token,
            expected_commits=expected_commits,
            max_pages=max_pages,
        )

    async def _fetch_consistent_bundle(
        self,
        owner: str,
        repo: str,
        pull_number: int,
        *,
        token: str,
        include_commits: bool = True,
        max_consistency_retries: int = 1,
        raise_on_instability: bool = True,
    ) -> _ConsistentPRBundle:
        """Fetch PR metadata, files, and commits while ensuring base/head SHAs stay stable."""
        attempts = max(0, max_consistency_retries) + 1
        last_bundle: _ConsistentPRBundle | None = None

        for attempt in range(attempts):
            pr = await self.get_pull_request(
                owner,
                repo,
                pull_number,
                token=token,
                resolve_merge_base=True,
            )
            files_res = await self.list_pull_request_files(
                owner,
                repo,
                pull_number,
                token=token,
                expected_changed_files=pr.changed_files_count,
            )
            if include_commits:
                commits_res = await self.list_pull_request_commits(
                    owner,
                    repo,
                    pull_number,
                    token=token,
                    expected_commits=pr.commits_count,
                )
            else:
                commits_res = PullRequestCommitsResult()

            # Re-check PR references to ensure no push/rebase altered the PR mid-retrieval.
            latest_pr = await self.get_pull_request(
                owner,
                repo,
                pull_number,
                token=token,
                resolve_merge_base=False,
            )
            references_stable = (
                latest_pr.base_sha == pr.base_sha and latest_pr.head_sha == pr.head_sha
            )
            combined_warnings = list(
                dict.fromkeys(pr.warnings + files_res.warnings + commits_res.warnings)
            )
            if not references_stable:
                combined_warnings.append(
                    f"Pull request #{pull_number} references changed during retrieval "
                    f"(initial head={pr.head_sha[:8]}, latest head={latest_pr.head_sha[:8]})."
                )

            last_bundle = _ConsistentPRBundle(
                pr=pr,
                files=files_res,
                commits=commits_res,
                references_stable=references_stable,
                warnings=combined_warnings,
            )
            if references_stable:
                return last_bundle

            if attempt + 1 < attempts:
                logger.warning(
                    "PR #%s references changed during retrieval on %s/%s; retrying (%d/%d).",
                    pull_number,
                    owner,
                    repo,
                    attempt + 1,
                    attempts - 1,
                )
                continue

        assert last_bundle is not None
        if raise_on_instability:
            raise PullRequestConsistencyError(
                f"Pull request #{pull_number} was updated while retrieving data; please retry.",
                detail="Base or head commit SHA changed between initial and verification reads.",
            )
        return last_bundle

    async def get_pull_request_diff(
        self,
        owner: str,
        repo: str,
        pull_number: int,
        *,
        token: str,
        max_consistency_retries: int = 1,
    ) -> PullRequestDiffResult:
        """Retrieve consistent PR commit references and changed-file diff patches."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        bundle = await self._fetch_consistent_bundle(
            clean_owner,
            clean_repo,
            pull_number,
            token=token,
            include_commits=False,
            max_consistency_retries=max_consistency_retries,
            raise_on_instability=True,
        )
        pr = bundle.pr
        files = bundle.files.files
        return PullRequestDiffResult(
            repository=f"{clean_owner}/{clean_repo}",
            pull_request_number=pr.number,
            target_base_ref=pr.base_sha,
            base_ref=pr.merge_base_sha,
            head_ref=pr.head_sha,
            merge_base_resolved=pr.merge_base_resolved,
            references_stable=bundle.references_stable,
            files=files,
            total_additions=pr.additions if pr.additions is not None else sum(f.additions for f in files),
            total_deletions=pr.deletions if pr.deletions is not None else sum(f.deletions for f in files),
            total_changes=sum(f.changes for f in files),
            truncated=bundle.files.truncated,
            warnings=bundle.warnings,
        )

    async def validate_pull_request(
        self,
        owner: str,
        repo: str,
        pull_number: int,
        *,
        token: str,
        max_consistency_retries: int = 1,
    ) -> PullRequestValidationResult:
        """Validate PR metadata, completeness, duplicate paths, merge-base, and revision stability."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        bundle = await self._fetch_consistent_bundle(
            clean_owner,
            clean_repo,
            pull_number,
            token=token,
            include_commits=True,
            max_consistency_retries=max_consistency_retries,
            raise_on_instability=False,
        )
        pr = bundle.pr
        changed_files_complete = not bundle.files.truncated
        commits_complete = not bundle.commits.truncated
        missing_patches = [f.path for f in bundle.files.files if not f.patch_available]

        errors: list[str] = []
        if not bundle.references_stable:
            errors.append("Pull request base/head commit SHAs changed during retrieval.")
        if not changed_files_complete:
            errors.append("Pull request changed-file list is incomplete or truncated.")
        if not commits_complete:
            errors.append("Pull request commit list is incomplete or truncated.")
        if bundle.files.duplicate_paths_detected:
            errors.append("Duplicate file paths detected in changed-file response.")

        valid = len(errors) == 0
        return PullRequestValidationResult(
            valid=valid,
            repository=f"{clean_owner}/{clean_repo}",
            pull_request_number=pr.number,
            state=pr.state,
            draft=pr.draft,
            merged=pr.merged,
            is_fork=pr.is_fork,
            target_base_ref=pr.base_sha,
            base_ref=pr.merge_base_sha,
            head_ref=pr.head_sha,
            changed_files_complete=changed_files_complete,
            commits_complete=commits_complete,
            merge_base_resolved=pr.merge_base_resolved,
            references_stable=bundle.references_stable,
            duplicate_paths_detected=bundle.files.duplicate_paths_detected,
            missing_patches=missing_patches,
            warnings=bundle.warnings,
            errors=errors,
        )

    async def get_pull_request_analysis_input(
        self,
        owner: str,
        repo: str,
        pull_number: int,
        *,
        token: str,
        max_consistency_retries: int = 1,
    ) -> PullRequestAnalysisInput:
        """Prepare normalized PR metadata and change details prior to repository snapshot retrieval."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        bundle = await self._fetch_consistent_bundle(
            clean_owner,
            clean_repo,
            pull_number,
            token=token,
            include_commits=True,
            max_consistency_retries=max_consistency_retries,
            raise_on_instability=True,
        )
        pr = bundle.pr
        files = bundle.files.files

        additions = pr.additions if pr.additions is not None else sum(f.additions for f in files)
        deletions = pr.deletions if pr.deletions is not None else sum(f.deletions for f in files)
        commits_count = pr.commits_count if pr.commits_count is not None else len(bundle.commits.commits)

        return PullRequestAnalysisInput(
            source="github",
            repository=f"{clean_owner}/{clean_repo}",
            pull_request_number=pr.number,
            pull_request=PullRequestAnalysisHeader(
                title=pr.title,
                state=pr.state,
                draft=pr.draft,
                base_branch=pr.base_ref,
                head_branch=pr.head_ref,
                author=pr.author_login,
            ),
            target_base_ref=pr.base_sha,
            base_ref=pr.merge_base_sha,
            head_ref=pr.head_sha,
            summary=PullRequestAnalysisSummary(
                changed_files=pr.changed_files_count if pr.changed_files_count is not None else len(files),
                additions=additions,
                deletions=deletions,
                commits=commits_count,
            ),
            changed_files=[
                PullRequestAnalysisChangedFile(
                    path=f.path,
                    previous_path=f.previous_path,
                    status=f.status,
                    additions=f.additions,
                    deletions=f.deletions,
                    patch=f.patch,
                    patch_available=f.patch_available,
                )
                for f in files
            ],
            metadata=PullRequestAnalysisMetadata(
                changed_files_complete=not bundle.files.truncated,
                commits_complete=not bundle.commits.truncated,
                merge_base_resolved=pr.merge_base_resolved,
                references_stable=bundle.references_stable,
                warnings=bundle.warnings,
            ),
        )
