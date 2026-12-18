"""GitHub repository source snapshot retrieval for base and head PR commits."""

from __future__ import annotations

import asyncio
import base64
import time
from pathlib import PurePosixPath

from cloud.config import Settings, get_settings
from cloud.github.exceptions import (
    GitHubError,
    GitHubNotFoundError,
    GitHubPermissionError,
    GitHubTimeoutError,
    GitHubValidationError,
    PullRequestConsistencyError,
)
from cloud.github.github_api import GitHubAPIClient
from cloud.github.installation import InstallationService
from cloud.github.models import (
    ChangedFileInfo,
    RepositorySnapshot,
    RepositoryTree,
    SnapshotBuildResult,
    SnapshotChangedFile,
    SnapshotDiagnostics,
    SnapshotMetadata,
    TreeEntry,
)
from cloud.github.pull_requests import PullRequestService
from cloud.github.repositories import RepositoryService
from cloud.github.snapshot_validator import ALLOWED_CORE_CHANGE_STATUSES, SnapshotValidator
from cloud.github.token_manager import InstallationTokenManager
from cloud.utils.logger import get_logger
from cloud.utils.security import sanitize_repo_path, validate_github_identifier

logger = get_logger(__name__)

INCLUDED_EXTENSIONS: frozenset[str] = frozenset(
    {".ts", ".tsx", ".js", ".jsx", ".mts", ".cjs", ".mjs", ".json"}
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

EXCLUDED_BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".svg",
        ".mp4",
        ".mov",
        ".avi",
        ".mkv",
        ".mp3",
        ".wav",
        ".zip",
        ".tar",
        ".gz",
        ".tgz",
        ".7z",
        ".rar",
        ".pdf",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".otf",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".wasm",
        ".pyc",
        ".pyo",
        ".class",
        ".jar",
    }
)


class RepositorySizeLimitError(GitHubError):
    """Raised when a repository exceeds the configured maximum size limit."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=413, detail=message)


def is_git_lfs_pointer(text: str) -> bool:
    """Return True if decoded blob text is a Git LFS pointer specification file."""
    if not text:
        return False
    first_line = text.splitlines()[0].strip()
    return first_line == "version https://git-lfs.github.com/spec/v1"


def is_config_file(path: str) -> bool:
    """Return True if a path is a JS/TS module-resolution or workspace config file."""
    filename = PurePosixPath(path).name.lower()
    if filename in INCLUDED_CONFIG_FILENAMES:
        return True
    if filename.startswith("tsconfig.") and filename.endswith(".json"):
        return True
    return False


def is_sensitive_or_excluded_path(path: str) -> bool:
    """Return True if a path belongs to an excluded directory, lockfile, binary, or secret file."""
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
    if any(filename.endswith(ext) for ext in EXCLUDED_BINARY_EXTENSIONS):
        return True
    if filename.endswith(".min.js") or filename.endswith(".map"):
        return True
    return False


def is_relevant_source_file(path: str) -> bool:
    """Return True if a repository file should be included in the MVP source snapshot."""
    if is_sensitive_or_excluded_path(path):
        return False

    if is_config_file(path):
        return True
    posix = PurePosixPath(path)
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


def _normalize_single_changed_file(
    cf: ChangedFileInfo,
    *,
    warnings: list[str],
    excluded_non_source: list[str],
) -> tuple[SnapshotChangedFile | None, set[str]]:
    """Normalize one PR changed-file record or exclude it if non-source."""
    prev_path = cf.previous_path
    status = cf.status
    if status not in ALLOWED_CORE_CHANGE_STATUSES:
        warnings.append(
            f"Normalized unfamiliar changed-file status '{status}' for '{cf.path}' to 'modified'."
        )
        status = "modified"
    if status == "renamed" and (not prev_path or prev_path == cf.path):
        warnings.append(
            f"Renamed file '{cf.path}' lacked a distinct previous_path; normalized status to 'modified'."
        )
        status = "modified"
        prev_path = None

    if not is_relevant_source_file(cf.path) and not (prev_path and is_relevant_source_file(prev_path)):
        excluded_non_source.append(cf.path)
        warnings.append(
            f"Excluded unsupported or non-source changed file '{cf.path}' from source snapshot."
        )
        return None, set()

    paths = {cf.path}
    if prev_path:
        paths.add(prev_path)

    return (
        SnapshotChangedFile(
            path=cf.path,
            status=status,
            previous_path=prev_path,
            additions=cf.additions,
            deletions=cf.deletions,
            patch=cf.patch,
            patch_available=cf.patch_available,
        ),
        paths,
    )


def _normalize_changed_files_for_snapshot(
    raw_files: list[ChangedFileInfo],
    *,
    warnings: list[str],
    excluded_non_source: list[str],
) -> tuple[list[SnapshotChangedFile], set[str]]:
    """Deduplicate and normalize changed files for core-engine compatibility."""
    seen_paths: set[str] = set()
    normalized: list[SnapshotChangedFile] = []
    relevant_paths: set[str] = set()

    for cf in raw_files:
        if cf.path in seen_paths:
            warnings.append(f"Deduplicated repeated changed-file entry for '{cf.path}'.")
            continue
        seen_paths.add(cf.path)
        entry, paths = _normalize_single_changed_file(
            cf,
            warnings=warnings,
            excluded_non_source=excluded_non_source,
        )
        if entry is not None:
            normalized.append(entry)
            relevant_paths.update(paths)

    return normalized, relevant_paths


class RepositoryFetcher:
    """Retrieves, validates, and packages base and head source snapshots for GitHub PRs."""

    def __init__(
        self,
        *,
        api_client: GitHubAPIClient,
        installation_service: InstallationService,
        token_manager: InstallationTokenManager,
        repository_service: RepositoryService,
        pull_request_service: PullRequestService,
        settings: Settings | None = None,
        concurrency_limit: int | None = None,
        snapshot_validator: SnapshotValidator | None = None,
    ) -> None:
        self._api_client = api_client
        self._installation_service = installation_service
        self._token_manager = token_manager
        self._repository_service = repository_service
        self._pull_request_service = pull_request_service
        self._settings = settings or get_settings()
        self._concurrency_limit = max(
            1,
            concurrency_limit
            if concurrency_limit is not None
            else self._settings.SNAPSHOT_FETCH_CONCURRENCY,
        )
        self._validator = snapshot_validator or SnapshotValidator(settings=self._settings)

    async def _fetch_blob_text(
        self,
        owner: str,
        repo: str,
        blob_sha: str,
        *,
        token: str,
        semaphore: asyncio.Semaphore,
    ) -> tuple[str | None, str | None, int]:
        """Fetch and decode a single Git blob by SHA. Returns (text, failure_reason, byte_size)."""
        async with semaphore:
            payload = await self._api_client.get(
                f"/repos/{owner}/{repo}/git/blobs/{blob_sha}",
                token=token,
            )

        if not isinstance(payload, dict):
            return None, "invalid blob response", 0

        size = payload.get("size")
        max_bytes = self._settings.MAX_SOURCE_FILE_SIZE_KB * 1024
        if isinstance(size, int) and size > max_bytes:
            return None, f"exceeds max file size ({size} bytes > {max_bytes} bytes)", 0

        raw_content = payload.get("content")
        encoding = payload.get("encoding")
        if not isinstance(raw_content, str):
            return None, "missing blob content", 0

        decoded = decode_github_blob(raw_content, encoding)
        if decoded is None:
            return None, "binary or non-UTF-8 content", 0
        if is_git_lfs_pointer(decoded):
            return None, "Git LFS pointer file", 0

        encoded_len = len(decoded.encode("utf-8"))
        if encoded_len > max_bytes:
            return None, f"decoded file exceeds max file size ({max_bytes} bytes)", 0
        return decoded, None, encoded_len

    async def _fetch_content_at_ref(
        self,
        owner: str,
        repo: str,
        path: str,
        ref: str,
        *,
        token: str,
        semaphore: asyncio.Semaphore,
    ) -> tuple[str | None, str | None, int]:
        """Fallback content retrieval via GitHub Contents API for an immutable commit SHA."""
        async with semaphore:
            payload = await self._api_client.get(
                f"/repos/{owner}/{repo}/contents/{path}",
                token=token,
                params={"ref": ref},
            )
        if not isinstance(payload, dict) or payload.get("type") != "file":
            return None, "not a regular file", 0

        size = payload.get("size")
        max_bytes = self._settings.MAX_SOURCE_FILE_SIZE_KB * 1024
        if isinstance(size, int) and size > max_bytes:
            return None, f"exceeds max file size ({size} bytes > {max_bytes} bytes)", 0

        raw_content = payload.get("content")
        encoding = payload.get("encoding")
        if not isinstance(raw_content, str):
            return None, "missing file content", 0

        decoded = decode_github_blob(raw_content, encoding)
        if decoded is None:
            return None, "binary or non-UTF-8 content", 0
        if is_git_lfs_pointer(decoded):
            return None, "Git LFS pointer file", 0

        encoded_len = len(decoded.encode("utf-8"))
        if encoded_len > max_bytes:
            return None, f"decoded file exceeds max file size ({max_bytes} bytes)", 0
        return decoded, None, encoded_len

    @staticmethod
    def _evaluate_tree_entry(
        entry: TreeEntry,
        *,
        seen_paths: set[str],
        max_file_bytes: int,
        skipped_files: list[str],
        excluded_files: list[str],
        warnings: list[str],
    ) -> tuple[str, TreeEntry] | None:
        """Validate and filter a single tree entry for inclusion in candidate blobs."""
        try:
            safe_path = sanitize_repo_path(entry.path)
        except ValueError:
            excluded_files.append(entry.path)
            warnings.append(f"Skipped unsafe repository path '{entry.path}'.")
            return None

        if entry.type == "commit" or entry.mode == "160000":
            excluded_files.append(safe_path)
            warnings.append(f"Skipped Git submodule '{safe_path}'.")
            return None

        if entry.mode == "120000":
            excluded_files.append(safe_path)
            warnings.append(f"Skipped symbolic link '{safe_path}'.")
            return None

        if entry.type != "blob":
            return None

        if safe_path in seen_paths:
            warnings.append(f"Duplicate tree entry ignored for '{safe_path}'.")
            return None
        seen_paths.add(safe_path)

        if not is_relevant_source_file(safe_path):
            excluded_files.append(safe_path)
            return None

        if entry.size is not None and entry.size > max_file_bytes:
            skipped_files.append(safe_path)
            warnings.append(
                f"Skipped '{safe_path}' ({entry.size} bytes > {max_file_bytes} byte limit)."
            )
            return None

        return safe_path, entry

    @staticmethod
    def _apply_file_cap(
        candidates: dict[str, TreeEntry],
        *,
        prioritized_paths: set[str],
        max_files: int,
        skipped_files: list[str],
        warnings: list[str],
    ) -> tuple[dict[str, TreeEntry], bool]:
        """Enforce MAX_SOURCE_FILES while prioritizing changed and config files."""
        if len(candidates) <= max_files:
            return candidates, False

        ordered_paths = sorted(
            candidates.keys(),
            key=lambda p: (
                0 if p in prioritized_paths else (1 if is_config_file(p) else 2),
                p,
            ),
        )
        kept = set(ordered_paths[:max_files])
        skipped_files.extend(ordered_paths[max_files:])
        warnings.append(
            f"Repository contains more than MAX_SOURCE_FILES ({max_files}) relevant files; "
            "snapshot was truncated."
        )
        return {p: candidates[p] for p in kept}, True

    async def _select_tree_entries(
        self,
        tree: RepositoryTree,
        *,
        prioritized_paths: set[str],
        max_files: int,
        max_file_bytes: int,
        skipped_files: list[str],
        excluded_files: list[str],
        warnings: list[str],
    ) -> tuple[dict[str, TreeEntry], bool]:
        """Filter tree blobs to relevant source files within configured limits."""
        candidates: dict[str, TreeEntry] = {}
        seen_paths: set[str] = set()

        for entry in tree.entries:
            selected = self._evaluate_tree_entry(
                entry,
                seen_paths=seen_paths,
                max_file_bytes=max_file_bytes,
                skipped_files=skipped_files,
                excluded_files=excluded_files,
                warnings=warnings,
            )
            if selected is not None:
                safe_path, valid_entry = selected
                candidates[safe_path] = valid_entry

        return self._apply_file_cap(
            candidates,
            prioritized_paths=prioritized_paths,
            max_files=max_files,
            skipped_files=skipped_files,
            warnings=warnings,
        )

    async def _resolve_pr_trees(
        self,
        *,
        clean_owner: str,
        clean_repo: str,
        repo_full_name: str,
        base_ref: str,
        head_ref: str,
        is_fork: bool,
        head_repo_full_name: str | None,
        pull_request_number: int,
        inst_token: str,
        warnings: list[str],
    ) -> tuple[RepositoryTree, RepositoryTree | None, bool]:
        base_tree = await self._repository_service.get_tree_bounded(
            clean_owner,
            clean_repo,
            base_ref,
            token=inst_token,
            excluded_dirs=EXCLUDED_DIRECTORIES,
            max_entries=self._settings.MAX_TREE_ENTRIES,
        )

        head_tree: RepositoryTree | None = None
        head_tree_failed = False
        try:
            head_tree = await self._repository_service.get_tree_bounded(
                clean_owner,
                clean_repo,
                head_ref,
                token=inst_token,
                excluded_dirs=EXCLUDED_DIRECTORIES,
                max_entries=self._settings.MAX_TREE_ENTRIES,
            )
        except (GitHubNotFoundError, GitHubPermissionError) as exc:
            if is_fork:
                raise GitHubPermissionError(
                    f"Fork pull request #{pull_request_number} head commit '{head_ref}' from "
                    f"'{head_repo_full_name or 'fork'}' is inaccessible.",
                    status_code=403,
                ) from exc
            head_tree_failed = True
            warnings.append(
                f"Head commit tree '{head_ref}' was not accessible directly from '{repo_full_name}'; "
                "head snapshot may be incomplete."
            )

        if base_tree.truncated:
            warnings.append("Base repository Git tree was truncated by GitHub API.")
        if head_tree and head_tree.truncated:
            warnings.append("Head repository Git tree was truncated by GitHub API.")
        return base_tree, head_tree, head_tree_failed

    async def _fetch_deduplicated_blobs(
        self,
        *,
        clean_owner: str,
        clean_repo: str,
        base_entries: dict[str, TreeEntry],
        head_entries: dict[str, TreeEntry],
        inst_token: str,
        semaphore: asyncio.Semaphore,
        warnings: list[str],
    ) -> tuple[dict[str, str], dict[str, str], int, int, bool]:
        """Download unique blob SHAs once within the cumulative size budget."""
        total_entry_refs = len(base_entries) + len(head_entries)
        needed_blob_shas = {e.sha for e in base_entries.values()} | {e.sha for e in head_entries.values()}
        blob_reuse_count = max(0, total_entry_refs - len(needed_blob_shas))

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
            text, reason, byte_len = result
            if text is None:
                failed_blob_shas[sha] = reason or "unreadable content"
                continue
            if total_fetched_bytes + byte_len > size_budget_bytes:
                budget_exceeded = True
                failed_blob_shas[sha] = "cumulative snapshot size budget exceeded"
                continue
            total_fetched_bytes += byte_len
            blob_cache[sha] = text

        if budget_exceeded:
            warnings.append(
                f"Cumulative source snapshot exceeded MAX_REPOSITORY_SIZE_MB ({self._settings.MAX_REPOSITORY_SIZE_MB} MB)."
            )
        return blob_cache, failed_blob_shas, total_fetched_bytes, blob_reuse_count, budget_exceeded

    @staticmethod
    def _populate_revision_files(
        entries: dict[str, TreeEntry],
        *,
        revision_label: str,
        blob_cache: dict[str, str],
        failed_blob_shas: dict[str, str],
        skipped_files: list[str],
        failed_files: list[str],
        warnings: list[str],
    ) -> dict[str, str]:
        files_map: dict[str, str] = {}
        for path, entry in entries.items():
            if entry.sha in blob_cache:
                files_map[path] = blob_cache[entry.sha]
            elif entry.sha in failed_blob_shas:
                skipped_files.append(path)
                failed_files.append(path)
                warnings.append(
                    f"Skipped {revision_label} file '{path}': {failed_blob_shas[entry.sha]}."
                )
        return files_map

    async def _fill_missing_changed_file(
        self,
        *,
        clean_owner: str,
        clean_repo: str,
        target_path: str,
        ref: str,
        revision_label: str,
        target_files: dict[str, str],
        inst_token: str,
        semaphore: asyncio.Semaphore,
        total_fetched_bytes: int,
        size_budget_bytes: int,
        skipped_files: list[str],
        failed_files: list[str],
        warnings: list[str],
    ) -> tuple[int, bool, int]:
        """Fetch one relevant changed file missing from truncated/unavailable trees."""
        if (
            not is_relevant_source_file(target_path)
            or target_path in target_files
            or target_path in skipped_files
        ):
            return total_fetched_bytes, False, 0

        try:
            text, reason, byte_len = await self._fetch_content_at_ref(
                clean_owner,
                clean_repo,
                target_path,
                ref,
                token=inst_token,
                semaphore=semaphore,
            )
        except GitHubError as exc:
            skipped_files.append(target_path)
            failed_files.append(target_path)
            warnings.append(
                f"Failed to retrieve {revision_label} changed file '{target_path}': {exc.message}."
            )
            return total_fetched_bytes, False, 1

        if text is None:
            skipped_files.append(target_path)
            failed_files.append(target_path)
            warnings.append(f"Skipped {revision_label} changed file '{target_path}': {reason}.")
            return total_fetched_bytes, False, 0

        if total_fetched_bytes + byte_len > size_budget_bytes:
            skipped_files.append(target_path)
            failed_files.append(target_path)
            warnings.append(
                f"Skipped {revision_label} changed file '{target_path}': cumulative size budget exceeded."
            )
            return total_fetched_bytes, True, 0

        target_files[target_path] = text
        return total_fetched_bytes + byte_len, False, 0

    async def _fill_all_missing_changed_files(
        self,
        *,
        clean_owner: str,
        clean_repo: str,
        snapshot_changed_files: list[SnapshotChangedFile],
        base_ref: str,
        head_ref: str,
        base_files: dict[str, str],
        head_files: dict[str, str],
        inst_token: str,
        semaphore: asyncio.Semaphore,
        total_fetched_bytes: int,
        skipped_files: list[str],
        failed_files: list[str],
        warnings: list[str],
    ) -> tuple[int, bool, int]:
        """Fill any relevant changed files absent from truncated or partial trees."""
        size_budget_bytes = self._settings.MAX_REPOSITORY_SIZE_MB * 1024 * 1024
        budget_exceeded = False
        content_fetch_errors = 0

        targets: list[tuple[str, str, str, dict[str, str]]] = []
        for cf in snapshot_changed_files:
            if cf.status != "added":
                targets.append((cf.previous_path or cf.path, base_ref, "base", base_files))
            if cf.status not in {"deleted", "removed"}:
                targets.append((cf.path, head_ref, "head", head_files))

        for target_path, ref, label, target_map in targets:
            total_fetched_bytes, hit_budget, errs = await self._fill_missing_changed_file(
                clean_owner=clean_owner,
                clean_repo=clean_repo,
                target_path=target_path,
                ref=ref,
                revision_label=label,
                target_files=target_map,
                inst_token=inst_token,
                semaphore=semaphore,
                total_fetched_bytes=total_fetched_bytes,
                size_budget_bytes=size_budget_bytes,
                skipped_files=skipped_files,
                failed_files=failed_files,
                warnings=warnings,
            )
            budget_exceeded = budget_exceeded or hit_budget
            content_fetch_errors += errs

        return total_fetched_bytes, budget_exceeded, content_fetch_errors

    async def _verify_references_stable(
        self,
        *,
        clean_owner: str,
        clean_repo: str,
        pull_request_number: int,
        expected_base_sha: str,
        expected_head_sha: str,
        inst_token: str,
    ) -> None:
        latest_pr = await self._pull_request_service.get_pull_request(
            clean_owner,
            clean_repo,
            pull_request_number,
            token=inst_token,
            resolve_merge_base=False,
        )
        if latest_pr.base_sha != expected_base_sha or latest_pr.head_sha != expected_head_sha:
            raise PullRequestConsistencyError(
                f"Pull request #{pull_request_number} references changed while generating snapshot.",
                detail="Base or head commit SHA changed between PR retrieval and snapshot completion.",
            )

    async def _select_base_and_head_entries(
        self,
        *,
        base_tree: RepositoryTree,
        head_tree: RepositoryTree | None,
        prioritized_paths: set[str],
        skipped_files: list[str],
        excluded_files: list[str],
        warnings: list[str],
    ) -> tuple[dict[str, TreeEntry], bool, dict[str, TreeEntry], bool]:
        max_file_bytes = self._settings.MAX_SOURCE_FILE_SIZE_KB * 1024
        max_files = self._settings.MAX_SOURCE_FILES
        base_entries, base_truncated = await self._select_tree_entries(
            base_tree,
            prioritized_paths=prioritized_paths,
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            skipped_files=skipped_files,
            excluded_files=excluded_files,
            warnings=warnings,
        )
        if head_tree is None:
            return base_entries, base_truncated, {}, False
        head_entries, head_truncated = await self._select_tree_entries(
            head_tree,
            prioritized_paths=prioritized_paths,
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            skipped_files=skipped_files,
            excluded_files=excluded_files,
            warnings=warnings,
        )
        return base_entries, base_truncated, head_entries, head_truncated

    @staticmethod
    def _compute_completeness_flags(
        *,
        base_tree_truncated: bool,
        head_tree: RepositoryTree | None,
        head_tree_failed: bool,
        base_files_truncated: bool,
        head_files_truncated: bool,
        pr_files_truncated: bool,
        budget_exceeded: bool,
        content_fetch_errors: int,
        failed_blob_shas: dict[str, str],
    ) -> tuple[bool, bool, bool, bool, bool]:
        tree_truncated = base_tree_truncated or (head_tree is not None and head_tree.truncated)
        files_truncated = pr_files_truncated or base_files_truncated or head_files_truncated
        shared_failure = budget_exceeded or content_fetch_errors > 0 or bool(failed_blob_shas)
        base_complete = not (base_tree_truncated or base_files_truncated or shared_failure)
        head_truncated = head_tree.truncated if head_tree is not None else True
        head_complete = not (
            head_truncated or head_files_truncated or head_tree_failed or shared_failure
        )
        snapshot_complete = base_complete and head_complete and not files_truncated and not tree_truncated
        return tree_truncated, files_truncated, base_complete, head_complete, snapshot_complete

    async def _build_snapshot_once(
        self,
        *,
        resolved_installation_id: int,
        clean_owner: str,
        clean_repo: str,
        repo_full_name: str,
        repo_size_kb: int | None,
        pull_request_number: int,
        allow_target_base_fallback: bool,
    ) -> SnapshotBuildResult:
        started_at = time.monotonic()
        inst_token = await self._token_manager.get_token(resolved_installation_id)

        pr_info = await self._pull_request_service.get_pull_request(
            clean_owner,
            clean_repo,
            pull_request_number,
            token=inst_token,
            resolve_merge_base=True,
        )
        if not pr_info.merge_base_resolved and not allow_target_base_fallback:
            raise GitHubValidationError(
                f"Unable to resolve merge-base commit SHA for pull request #{pull_request_number}."
            )

        files_result = await self._pull_request_service.list_pull_request_files(
            clean_owner,
            clean_repo,
            pull_request_number,
            token=inst_token,
            expected_changed_files=pr_info.changed_files_count,
        )

        target_base_ref = pr_info.base_sha
        comparison_mode = "merge_base" if pr_info.merge_base_sha else "target_base_fallback"
        base_ref = pr_info.merge_base_sha or pr_info.base_sha
        head_ref = pr_info.head_sha

        warnings: list[str] = [*pr_info.warnings, *files_result.warnings]
        if pr_info.is_fork:
            warnings.append(
                "Pull request originates from a fork; head snapshot is retrieved only if head objects are accessible."
            )

        excluded_non_source_changed: list[str] = []
        snapshot_changed_files, prioritized_paths = _normalize_changed_files_for_snapshot(
            files_result.files,
            warnings=warnings,
            excluded_non_source=excluded_non_source_changed,
        )

        base_tree, head_tree, head_tree_failed = await self._resolve_pr_trees(
            clean_owner=clean_owner,
            clean_repo=clean_repo,
            repo_full_name=repo_full_name,
            base_ref=base_ref,
            head_ref=head_ref,
            is_fork=pr_info.is_fork,
            head_repo_full_name=pr_info.head_repo_full_name,
            pull_request_number=pull_request_number,
            inst_token=inst_token,
            warnings=warnings,
        )

        skipped_files: list[str] = []
        excluded_files: list[str] = []
        failed_files: list[str] = []
        base_entries, base_files_truncated, head_entries, head_files_truncated = (
            await self._select_base_and_head_entries(
                base_tree=base_tree,
                head_tree=head_tree,
                prioritized_paths=prioritized_paths,
                skipped_files=skipped_files,
                excluded_files=excluded_files,
                warnings=warnings,
            )
        )

        semaphore = asyncio.Semaphore(self._concurrency_limit)
        (
            blob_cache,
            failed_blob_shas,
            total_fetched_bytes,
            blob_reuse_count,
            budget_exceeded,
        ) = await self._fetch_deduplicated_blobs(
            clean_owner=clean_owner,
            clean_repo=clean_repo,
            base_entries=base_entries,
            head_entries=head_entries,
            inst_token=inst_token,
            semaphore=semaphore,
            warnings=warnings,
        )

        base_files = self._populate_revision_files(
            base_entries,
            revision_label="base",
            blob_cache=blob_cache,
            failed_blob_shas=failed_blob_shas,
            skipped_files=skipped_files,
            failed_files=failed_files,
            warnings=warnings,
        )
        head_files = self._populate_revision_files(
            head_entries,
            revision_label="head",
            blob_cache=blob_cache,
            failed_blob_shas=failed_blob_shas,
            skipped_files=skipped_files,
            failed_files=failed_files,
            warnings=warnings,
        )

        total_fetched_bytes, missing_budget, content_fetch_errors = (
            await self._fill_all_missing_changed_files(
                clean_owner=clean_owner,
                clean_repo=clean_repo,
                snapshot_changed_files=snapshot_changed_files,
                base_ref=base_ref,
                head_ref=head_ref,
                base_files=base_files,
                head_files=head_files,
                inst_token=inst_token,
                semaphore=semaphore,
                total_fetched_bytes=total_fetched_bytes,
                skipped_files=skipped_files,
                failed_files=failed_files,
                warnings=warnings,
            )
        )
        budget_exceeded = budget_exceeded or missing_budget

        await self._verify_references_stable(
            clean_owner=clean_owner,
            clean_repo=clean_repo,
            pull_request_number=pull_request_number,
            expected_base_sha=pr_info.base_sha,
            expected_head_sha=pr_info.head_sha,
            inst_token=inst_token,
        )
        references_stable = True

        (
            tree_truncated,
            files_truncated,
            base_complete,
            head_complete,
            snapshot_complete,
        ) = self._compute_completeness_flags(
            base_tree_truncated=base_tree.truncated,
            head_tree=head_tree,
            head_tree_failed=head_tree_failed,
            base_files_truncated=base_files_truncated,
            head_files_truncated=head_files_truncated,
            pr_files_truncated=files_result.truncated,
            budget_exceeded=budget_exceeded,
            content_fetch_errors=content_fetch_errors,
            failed_blob_shas=failed_blob_shas,
        )

        unique_paths = set(base_files.keys()) | set(head_files.keys())
        deduped_skipped = list(dict.fromkeys(skipped_files))
        deduped_excluded = list(dict.fromkeys(excluded_files))
        deduped_failed = list(dict.fromkeys(failed_files))
        deduped_warnings = list(dict.fromkeys(warnings))

        snapshot = RepositorySnapshot(
            source="github",
            repository=repo_full_name,
            pull_request_number=pull_request_number,
            base_ref=base_ref,
            head_ref=head_ref,
            target_base_ref=target_base_ref,
            changed_files=snapshot_changed_files,
            base_files={k: base_files[k] for k in sorted(base_files)},
            head_files={k: head_files[k] for k in sorted(head_files)},
            metadata=SnapshotMetadata(
                total_files=len(unique_paths),
                base_files_count=len(base_files),
                head_files_count=len(head_files),
                changed_files_count=len(snapshot_changed_files),
                snapshot_complete=snapshot_complete,
                comparison_mode=comparison_mode,  # type: ignore[arg-type]
                warnings=deduped_warnings,
                skipped_files=deduped_skipped,
                repository_size_kb=repo_size_kb,
                tree_truncated=tree_truncated,
                files_truncated=files_truncated,
            ),
        )

        validation = self._validator.validate(
            snapshot,
            require_complete=False,
            references_stable=references_stable,
        )
        if not validation.valid:
            raise GitHubValidationError(
                f"Generated snapshot failed validation: {'; '.join(validation.errors)}"
            )

        duration = round(time.monotonic() - started_at, 3)
        diagnostics = SnapshotDiagnostics(
            installation_id=resolved_installation_id,
            pull_request_title=pr_info.title,
            base_tree_entry_count=len(base_tree.entries),
            head_tree_entry_count=len(head_tree.entries) if head_tree else 0,
            base_snapshot_complete=base_complete,
            head_snapshot_complete=head_complete,
            changed_files_complete=not files_result.truncated,
            references_stable=references_stable,
            excluded_file_count=len(deduped_excluded),
            excluded_files=deduped_excluded,
            excluded_non_source_changed_files=excluded_non_source_changed,
            failed_file_count=len(deduped_failed),
            failed_files=deduped_failed,
            downloaded_bytes=total_fetched_bytes,
            blob_reuse_count=blob_reuse_count,
            duration_seconds=duration,
        )

        logger.info(
            "Snapshot built for %s PR #%s: base_files=%d head_files=%d changed=%d "
            "downloaded_bytes=%d blob_reuse=%d complete=%s duration=%.3fs",
            repo_full_name,
            pull_request_number,
            len(base_files),
            len(head_files),
            len(snapshot_changed_files),
            total_fetched_bytes,
            blob_reuse_count,
            snapshot_complete,
            duration,
        )
        return SnapshotBuildResult(snapshot=snapshot, diagnostics=diagnostics)

    async def fetch_pr_snapshot_with_report(
        self,
        *,
        owner: str,
        repository: str,
        pull_request_number: int,
        user_token: str,
        installation_id: int | None = None,
        allow_target_base_fallback: bool = False,
    ) -> SnapshotBuildResult:
        """Fetch base and head source snapshots with full operational diagnostics."""
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repository, kind="repository")
        if pull_request_number <= 0:
            raise ValueError("pull_request_number must be a positive integer.")

        if installation_id is not None:
            resolved_installation_id = installation_id
            repo_info = await self._installation_service.verify_repository_access(
                installation_id,
                clean_owner,
                clean_repo,
                user_token=user_token,
            )
        else:
            resolved_installation_id, repo_info = (
                await self._installation_service.resolve_repository_installation(
                    clean_owner,
                    clean_repo,
                    user_token=user_token,
                )
            )

        max_repo_size_kb = self._settings.MAX_REPOSITORY_SIZE_MB * 1024
        if repo_info.size_kb is not None and repo_info.size_kb > max_repo_size_kb:
            raise RepositorySizeLimitError(
                f"Repository '{repo_info.full_name}' size ({repo_info.size_kb} KB) exceeds "
                f"configured MAX_REPOSITORY_SIZE_MB ({self._settings.MAX_REPOSITORY_SIZE_MB} MB)."
            )

        attempts = max(0, self._settings.SNAPSHOT_MAX_RETRIES) + 1
        last_consistency_exc: PullRequestConsistencyError | None = None

        async def _execute() -> SnapshotBuildResult:
            nonlocal last_consistency_exc
            for attempt in range(attempts):
                try:
                    return await self._build_snapshot_once(
                        resolved_installation_id=resolved_installation_id,
                        clean_owner=clean_owner,
                        clean_repo=clean_repo,
                        repo_full_name=repo_info.full_name,
                        repo_size_kb=repo_info.size_kb,
                        pull_request_number=pull_request_number,
                        allow_target_base_fallback=allow_target_base_fallback,
                    )
                except PullRequestConsistencyError as exc:
                    last_consistency_exc = exc
                    if attempt + 1 < attempts:
                        logger.warning(
                            "PR #%s references changed on %s; retrying snapshot (%d/%d).",
                            pull_request_number,
                            repo_info.full_name,
                            attempt + 1,
                            attempts - 1,
                        )
                        continue
                    raise
            assert last_consistency_exc is not None
            raise last_consistency_exc

        try:
            return await asyncio.wait_for(
                _execute(),
                timeout=self._settings.SNAPSHOT_OPERATION_TIMEOUT,
            )
        except asyncio.TimeoutError as exc:
            raise GitHubTimeoutError(
                f"Repository snapshot operation timed out after {self._settings.SNAPSHOT_OPERATION_TIMEOUT}s."
            ) from exc

    async def fetch_pr_snapshot(
        self,
        *,
        owner: str,
        repository: str,
        pull_request_number: int,
        user_token: str,
        installation_id: int | None = None,
        allow_target_base_fallback: bool = False,
    ) -> RepositorySnapshot:
        """Fetch base and head source snapshots for a GitHub pull request."""
        result = await self.fetch_pr_snapshot_with_report(
            owner=owner,
            repository=repository,
            pull_request_number=pull_request_number,
            user_token=user_token,
            installation_id=installation_id,
            allow_target_base_fallback=allow_target_base_fallback,
        )
        return result.snapshot
