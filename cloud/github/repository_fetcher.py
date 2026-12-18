"""GitHub repository source snapshot retrieval for base and head PR commits."""

from __future__ import annotations

import asyncio
import base64
from pathlib import PurePosixPath

from cloud.config import Settings, get_settings
from cloud.github.exceptions import GitHubError, GitHubNotFoundError
from cloud.github.github_api import GitHubAPIClient
from cloud.github.installation import InstallationService
from cloud.github.models import (
    ChangedFileInfo,
    RepositorySnapshot,
    RepositoryTree,
    SnapshotChangedFile,
    SnapshotMetadata,
    TreeEntry,
)
from cloud.github.pull_requests import PullRequestService
from cloud.github.repositories import RepositoryService
from cloud.github.token_manager import InstallationTokenManager
from cloud.utils.logger import get_logger
from cloud.utils.security import sanitize_repo_path, validate_github_identifier

logger = get_logger(__name__)

INCLUDED_EXTENSIONS: frozenset[str] = frozenset(
    {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json"}
)

INCLUDED_CONFIG_FILENAMES: frozenset[str] = frozenset(
    {
        "package.json",
        "tsconfig.json",
        "jsconfig.json",
    }
)

EXCLUDED_DIRECTORIES: frozenset[str] = frozenset(
    {
        "node_modules",
        ".git",
        "dist",
        "build",
        "coverage",
        ".venv",
        "venv",
        "__pycache__",
        ".next",
        ".nuxt",
        ".pytest_cache",
        ".mypy_cache",
        "out",
    }
)

EXCLUDED_FILENAMES: frozenset[str] = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "bun.lockb",
        ".ds_store",
    }
)

EXCLUDED_SENSITIVE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".crt",
        ".der",
        ".jks",
        ".keystore",
        ".kdbx",
    }
)


class RepositorySizeLimitError(GitHubError):
    """Raised when a repository exceeds the configured maximum size limit."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=413, detail=message)


def is_sensitive_or_excluded_path(path: str) -> bool:
    """Return True if a path belongs to an excluded directory, lockfile, or secret file."""
    posix = PurePosixPath(path)
    parts_lower = [part.lower() for part in posix.parts]
    if any(part in EXCLUDED_DIRECTORIES for part in parts_lower[:-1]):
        return True

    filename = posix.name.lower()
    if filename in EXCLUDED_FILENAMES:
        return True
    if filename == ".env" or filename.startswith(".env."):
        return True
    if filename in {"id_rsa", "id_ed25519", "id_ecdsa"}:
        return True
    if any(filename.endswith(ext) for ext in EXCLUDED_SENSITIVE_EXTENSIONS):
        return True
    if filename.endswith(".min.js") or filename.endswith(".map"):
        return True
    return False


def is_relevant_source_file(path: str) -> bool:
    """Return True if a repository file should be included in the MVP source snapshot."""
    if is_sensitive_or_excluded_path(path):
        return False

    posix = PurePosixPath(path)
    filename = posix.name.lower()
    if filename in INCLUDED_CONFIG_FILENAMES:
        return True
    if filename.startswith("tsconfig.") and filename.endswith(".json"):
        return True
    return posix.suffix.lower() in INCLUDED_EXTENSIONS


def decode_github_blob(raw_content: str, encoding: str | None) -> str | None:
    """Decode GitHub base64 blob content into UTF-8 text; return None for binary data."""
    if encoding == "utf-8" or encoding is None:
        return None if "\x00" in raw_content else raw_content
    if encoding != "base64":
        return None

    try:
        raw_bytes = base64.b64decode(raw_content, validate=False)
    except Exception:
        return None

    if b"\x00" in raw_bytes:
        return None
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return None


class RepositoryFetcher:
    """Retrieves base and head source snapshots for GitHub pull requests."""

    def __init__(
        self,
        *,
        api_client: GitHubAPIClient,
        installation_service: InstallationService,
        token_manager: InstallationTokenManager,
        repository_service: RepositoryService,
        pull_request_service: PullRequestService,
        settings: Settings | None = None,
        concurrency_limit: int = 10,
    ) -> None:
        self._api_client = api_client
        self._installation_service = installation_service
        self._token_manager = token_manager
        self._repository_service = repository_service
        self._pull_request_service = pull_request_service
        self._settings = settings or get_settings()
        self._concurrency_limit = max(1, concurrency_limit)

    async def _fetch_blob_text(
        self,
        owner: str,
        repo: str,
        blob_sha: str,
        *,
        token: str,
        semaphore: asyncio.Semaphore,
    ) -> tuple[str | None, str | None]:
        """Fetch and decode a single Git blob by SHA. Returns (text, failure_reason)."""
        async with semaphore:
            payload = await self._api_client.get(
                f"/repos/{owner}/{repo}/git/blobs/{blob_sha}",
                token=token,
            )

        if not isinstance(payload, dict):
            return None, "invalid blob response"

        size = payload.get("size")
        max_bytes = self._settings.MAX_SOURCE_FILE_SIZE_KB * 1024
        if isinstance(size, int) and size > max_bytes:
            return None, f"exceeds max file size ({size} bytes > {max_bytes} bytes)"

        raw_content = payload.get("content")
        encoding = payload.get("encoding")
        if not isinstance(raw_content, str):
            return None, "missing blob content"

        decoded = decode_github_blob(raw_content, encoding)
        if decoded is None:
            return None, "binary or non-UTF-8 content"
        if len(decoded.encode("utf-8")) > max_bytes:
            return None, f"decoded file exceeds max file size ({max_bytes} bytes)"
        return decoded, None

    async def _fetch_content_at_ref(
        self,
        owner: str,
        repo: str,
        path: str,
        ref: str,
        *,
        token: str,
        semaphore: asyncio.Semaphore,
    ) -> tuple[str | None, str | None]:
        """Fallback content retrieval via GitHub Contents API for an immutable commit SHA."""
        async with semaphore:
            payload = await self._api_client.get(
                f"/repos/{owner}/{repo}/contents/{path}",
                token=token,
                params={"ref": ref},
            )
        if not isinstance(payload, dict) or payload.get("type") != "file":
            return None, "not a file"

        size = payload.get("size")
        max_bytes = self._settings.MAX_SOURCE_FILE_SIZE_KB * 1024
        if isinstance(size, int) and size > max_bytes:
            return None, f"exceeds max file size ({size} bytes > {max_bytes} bytes)"

        raw_content = payload.get("content")
        encoding = payload.get("encoding")
        if not isinstance(raw_content, str):
            return None, "missing file content"

        decoded = decode_github_blob(raw_content, encoding)
        if decoded is None:
            return None, "binary or non-UTF-8 content"
        return decoded, None

    async def _select_tree_entries(
        self,
        tree: RepositoryTree,
        *,
        prioritized_paths: set[str],
        max_files: int,
        max_file_bytes: int,
        skipped_files: list[str],
        warnings: list[str],
    ) -> tuple[dict[str, TreeEntry], bool]:
        """Filter tree blobs to relevant source files within configured file limits."""
        candidates: dict[str, TreeEntry] = {}
        for entry in tree.entries:
            if entry.type != "blob":
                continue
            try:
                safe_path = sanitize_repo_path(entry.path)
            except ValueError:
                warnings.append(f"Skipped unsafe repository path '{entry.path}'.")
                continue

            if not is_relevant_source_file(safe_path):
                continue

            if entry.size is not None and entry.size > max_file_bytes:
                skipped_files.append(safe_path)
                warnings.append(
                    f"Skipped '{safe_path}' ({entry.size} bytes > {max_file_bytes} byte limit)."
                )
                continue

            candidates[safe_path] = entry

        files_truncated = False
        if len(candidates) > max_files:
            files_truncated = True
            ordered_paths = sorted(
                candidates.keys(),
                key=lambda p: (0 if p in prioritized_paths else 1, p),
            )
            kept = set(ordered_paths[:max_files])
            for dropped in ordered_paths[max_files:]:
                skipped_files.append(dropped)
            candidates = {p: candidates[p] for p in kept}
            warnings.append(
                f"Repository contains more than MAX_SOURCE_FILES ({max_files}) relevant files; "
                "snapshot was truncated."
            )

        return candidates, files_truncated

    async def fetch_pr_snapshot(
        self,
        *,
        installation_id: int,
        owner: str,
        repository: str,
        pull_request_number: int,
        user_token: str,
    ) -> RepositorySnapshot:
        """Fetch base and head source snapshots for a GitHub pull request."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repository, kind="repository")
        if pull_request_number <= 0:
            raise ValueError("pull_request_number must be a positive integer.")

        # 1. Verify user and installation access before using installation token.
        repo_info = await self._installation_service.verify_repository_access(
            installation_id,
            clean_owner,
            clean_repo,
            user_token=user_token,
        )
        max_repo_size_kb = self._settings.MAX_REPOSITORY_SIZE_MB * 1024
        if repo_info.size_kb is not None and repo_info.size_kb > max_repo_size_kb:
            raise RepositorySizeLimitError(
                f"Repository '{repo_info.full_name}' size ({repo_info.size_kb} KB) exceeds "
                f"configured MAX_REPOSITORY_SIZE_MB ({self._settings.MAX_REPOSITORY_SIZE_MB} MB)."
            )

        inst_token = await self._token_manager.get_token(installation_id)

        # 2. Retrieve PR metadata (including merge-base SHA) and changed files.
        pr_info = await self._pull_request_service.get_pull_request(
            clean_owner,
            clean_repo,
            pull_request_number,
            token=inst_token,
            resolve_merge_base=True,
        )
        files_result = await self._pull_request_service.list_pull_request_files(
            clean_owner,
            clean_repo,
            pull_request_number,
            token=inst_token,
            expected_changed_files=pr_info.changed_files_count,
        )

        target_base_ref = pr_info.base_sha
        comparison_mode: str = "merge_base" if pr_info.merge_base_sha else "target_base_fallback"
        base_ref = pr_info.merge_base_sha or pr_info.base_sha
        head_ref = pr_info.head_sha

        warnings: list[str] = []
        warnings.extend(pr_info.warnings)
        warnings.extend(files_result.warnings)
        if pr_info.is_fork:
            warnings.append(
                "Pull request originates from a fork; head snapshot is retrieved via base repository commit ref if accessible."
            )

        changed_files_list: list[ChangedFileInfo] = files_result.files
        prioritized_paths: set[str] = set()
        for cf in changed_files_list:
            prioritized_paths.add(cf.path)
            if cf.previous_path:
                prioritized_paths.add(cf.previous_path)

        # 3. Retrieve base and head Git trees using immutable commit SHAs.
        base_tree = await self._repository_service.get_tree(
            clean_owner,
            clean_repo,
            base_ref,
            token=inst_token,
            recursive=True,
        )

        head_tree: RepositoryTree | None = None
        head_tree_failed = False
        try:
            head_tree = await self._repository_service.get_tree(
                clean_owner,
                clean_repo,
                head_ref,
                token=inst_token,
                recursive=True,
            )
        except GitHubNotFoundError:
            head_tree_failed = True
            warnings.append(
                f"Head commit tree '{head_ref}' was not accessible directly from '{repo_info.full_name}'; "
                "head snapshot may be incomplete."
            )

        tree_truncated = bool(base_tree.truncated or (head_tree and head_tree.truncated))
        if base_tree.truncated:
            warnings.append("Base repository Git tree was truncated by GitHub API.")
        if head_tree and head_tree.truncated:
            warnings.append("Head repository Git tree was truncated by GitHub API.")

        skipped_files: list[str] = []
        max_file_bytes = self._settings.MAX_SOURCE_FILE_SIZE_KB * 1024
        max_files = self._settings.MAX_SOURCE_FILES

        base_entries, base_files_truncated = await self._select_tree_entries(
            base_tree,
            prioritized_paths=prioritized_paths,
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            skipped_files=skipped_files,
            warnings=warnings,
        )
        head_entries: dict[str, TreeEntry] = {}
        head_files_truncated = False
        if head_tree is not None:
            head_entries, head_files_truncated = await self._select_tree_entries(
                head_tree,
                prioritized_paths=prioritized_paths,
                max_files=max_files,
                max_file_bytes=max_file_bytes,
                skipped_files=skipped_files,
                warnings=warnings,
            )

        # 4. Deduplicate Git blob SHAs across base and head trees and retrieve concurrently.
        needed_blob_shas: set[str] = {entry.sha for entry in base_entries.values()}
        needed_blob_shas.update(entry.sha for entry in head_entries.values())

        semaphore = asyncio.Semaphore(self._concurrency_limit)
        blob_sha_list = sorted(needed_blob_shas)
        blob_results = await asyncio.gather(
            *(
                self._fetch_blob_text(
                    clean_owner,
                    clean_repo,
                    sha,
                    token=inst_token,
                    semaphore=semaphore,
                )
                for sha in blob_sha_list
            ),
            return_exceptions=True,
        )

        blob_cache: dict[str, str] = {}
        failed_blob_shas: dict[str, str] = {}
        total_fetched_bytes = 0
        size_budget_bytes = self._settings.MAX_REPOSITORY_SIZE_MB * 1024 * 1024
        budget_exceeded = False

        for sha, result in zip(blob_sha_list, blob_results):
            if isinstance(result, BaseException):
                failed_blob_shas[sha] = str(result)
                continue
            text, reason = result
            if text is None:
                failed_blob_shas[sha] = reason or "unreadable content"
                continue
            encoded_len = len(text.encode("utf-8"))
            if total_fetched_bytes + encoded_len > size_budget_bytes:
                budget_exceeded = True
                failed_blob_shas[sha] = "cumulative snapshot size budget exceeded"
                continue
            total_fetched_bytes += encoded_len
            blob_cache[sha] = text

        if budget_exceeded:
            warnings.append(
                f"Cumulative source snapshot exceeded MAX_REPOSITORY_SIZE_MB ({self._settings.MAX_REPOSITORY_SIZE_MB} MB)."
            )

        base_files: dict[str, str] = {}
        for path, entry in base_entries.items():
            if entry.sha in blob_cache:
                base_files[path] = blob_cache[entry.sha]
            elif entry.sha in failed_blob_shas:
                skipped_files.append(path)
                warnings.append(f"Skipped base file '{path}': {failed_blob_shas[entry.sha]}.")

        head_files: dict[str, str] = {}
        for path, entry in head_entries.items():
            if entry.sha in blob_cache:
                head_files[path] = blob_cache[entry.sha]
            elif entry.sha in failed_blob_shas:
                skipped_files.append(path)
                warnings.append(f"Skipped head file '{path}': {failed_blob_shas[entry.sha]}.")

        # 5. Ensure relevant changed files missing from truncated/unavailable trees are fetched via contents API.
        content_fetch_errors = 0
        for cf in changed_files_list:
            if cf.status != "added":
                base_target = cf.previous_path or cf.path
                if (
                    is_relevant_source_file(base_target)
                    and base_target not in base_files
                    and base_target not in skipped_files
                ):
                    try:
                        text, reason = await self._fetch_content_at_ref(
                            clean_owner,
                            clean_repo,
                            base_target,
                            base_ref,
                            token=inst_token,
                            semaphore=semaphore,
                        )
                        if text is not None:
                            base_files[base_target] = text
                        else:
                            skipped_files.append(base_target)
                            warnings.append(f"Skipped base changed file '{base_target}': {reason}.")
                    except GitHubError as exc:
                        content_fetch_errors += 1
                        warnings.append(
                            f"Failed to retrieve base changed file '{base_target}': {exc.message}."
                        )

            if cf.status != "deleted":
                if (
                    is_relevant_source_file(cf.path)
                    and cf.path not in head_files
                    and cf.path not in skipped_files
                ):
                    try:
                        text, reason = await self._fetch_content_at_ref(
                            clean_owner,
                            clean_repo,
                            cf.path,
                            head_ref,
                            token=inst_token,
                            semaphore=semaphore,
                        )
                        if text is not None:
                            head_files[cf.path] = text
                        else:
                            skipped_files.append(cf.path)
                            warnings.append(f"Skipped head changed file '{cf.path}': {reason}.")
                    except GitHubError as exc:
                        content_fetch_errors += 1
                        warnings.append(
                            f"Failed to retrieve head changed file '{cf.path}': {exc.message}."
                        )

        unique_paths = set(base_files.keys()) | set(head_files.keys())
        files_truncated = (
            files_result.truncated or base_files_truncated or head_files_truncated
        )
        snapshot_complete = not (
            tree_truncated
            or files_truncated
            or head_tree_failed
            or budget_exceeded
            or content_fetch_errors > 0
            or bool(failed_blob_shas)
        )

        # Deduplicate skipped_files and warnings while preserving order.
        deduped_skipped = list(dict.fromkeys(skipped_files))
        deduped_warnings = list(dict.fromkeys(warnings))

        snapshot_changed_files = [
            SnapshotChangedFile(
                path=cf.path,
                status=cf.status,
                previous_path=cf.previous_path,
                additions=cf.additions,
                deletions=cf.deletions,
                patch=cf.patch,
                patch_available=cf.patch_available,
            )
            for cf in changed_files_list
        ]

        return RepositorySnapshot(
            source="github",
            repository=repo_info.full_name,
            pull_request_number=pull_request_number,
            base_ref=base_ref,
            head_ref=head_ref,
            target_base_ref=target_base_ref,
            changed_files=snapshot_changed_files,
            base_files=base_files,
            head_files=head_files,
            metadata=SnapshotMetadata(
                total_files=len(unique_paths),
                base_files_count=len(base_files),
                head_files_count=len(head_files),
                changed_files_count=len(snapshot_changed_files),
                snapshot_complete=snapshot_complete,
                comparison_mode=comparison_mode,  # type: ignore[arg-type]
                warnings=deduped_warnings,
                skipped_files=deduped_skipped,
                repository_size_kb=repo_info.size_kb,
                tree_truncated=tree_truncated,
                files_truncated=files_truncated,
            ),
        )
