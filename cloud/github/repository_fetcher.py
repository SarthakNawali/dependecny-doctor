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

        is_target_relevant = is_relevant_source_file(cf.path)
        is_prev_relevant = bool(prev_path and is_relevant_source_file(prev_path))
        if not is_target_relevant and not is_prev_relevant:
            excluded_non_source.append(cf.path)
            warnings.append(
                f"Excluded unsupported or non-source changed file '{cf.path}' from source snapshot."
            )
            continue

        relevant_paths.add(cf.path)
        if prev_path:
            relevant_paths.add(prev_path)

        normalized.append(
            SnapshotChangedFile(
                path=cf.path,
                status=status,
                previous_path=prev_path,
                additions=cf.additions,
                deletions=cf.deletions,
                patch=cf.patch,
                patch_available=cf.patch_available,
            )
        )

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
            try:
                safe_path = sanitize_repo_path(entry.path)
            except ValueError:
                excluded_files.append(entry.path)
                warnings.append(f"Skipped unsafe repository path '{entry.path}'.")
                continue

            if entry.type == "commit" or entry.mode == "160000":
                excluded_files.append(safe_path)
                warnings.append(f"Skipped Git submodule '{safe_path}'.")
                continue

            if entry.mode == "120000":
                excluded_files.append(safe_path)
                warnings.append(f"Skipped symbolic link '{safe_path}'.")
                continue

            if entry.type != "blob":
                continue

            if safe_path in seen_paths:
                warnings.append(f"Duplicate tree entry ignored for '{safe_path}'.")
                continue
            seen_paths.add(safe_path)

            if not is_relevant_source_file(safe_path):
                excluded_files.append(safe_path)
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
                key=lambda p: (
                    0 if p in prioritized_paths else (1 if is_config_file(p) else 2),
                    p,
                ),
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

        warnings: list[str] = []
        warnings.extend(pr_info.warnings)
        warnings.extend(files_result.warnings)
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
            if pr_info.is_fork:
                raise GitHubPermissionError(
                    f"Fork pull request #{pull_request_number} head commit '{head_ref}' from "
                    f"'{pr_info.head_repo_full_name or 'fork'}' is inaccessible.",
                    status_code=403,
                ) from exc
            head_tree_failed = True
            warnings.append(
                f"Head commit tree '{head_ref}' was not accessible directly from '{repo_full_name}'; "
                "head snapshot may be incomplete."
            )

        tree_truncated = bool(base_tree.truncated or (head_tree and head_tree.truncated))
        if base_tree.truncated:
            warnings.append("Base repository Git tree was truncated by GitHub API.")
        if head_tree and head_tree.truncated:
            warnings.append("Head repository Git tree was truncated by GitHub API.")

        skipped_files: list[str] = []
        excluded_files: list[str] = []
        failed_files: list[str] = []
        max_file_bytes = self._settings.MAX_SOURCE_FILE_SIZE_KB * 1024
        max_files = self._settings.MAX_SOURCE_FILES

        base_entries, base_files_truncated = await self._select_tree_entries(
            base_tree,
            prioritized_paths=prioritized_paths,
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            skipped_files=skipped_files,
            excluded_files=excluded_files,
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
                excluded_files=excluded_files,
                warnings=warnings,
            )

        # Deduplicate Git blob SHAs across base and head trees.
        total_entry_refs = len(base_entries) + len(head_entries)
        needed_blob_shas: set[str] = {entry.sha for entry in base_entries.values()}
        needed_blob_shas.update(entry.sha for entry in head_entries.values())
        blob_reuse_count = max(0, total_entry_refs - len(needed_blob_shas))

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

        base_files: dict[str, str] = {}
        for path, entry in base_entries.items():
            if entry.sha in blob_cache:
                base_files[path] = blob_cache[entry.sha]
            elif entry.sha in failed_blob_shas:
                skipped_files.append(path)
                failed_files.append(path)
                warnings.append(f"Skipped base file '{path}': {failed_blob_shas[entry.sha]}.")

        head_files: dict[str, str] = {}
        for path, entry in head_entries.items():
            if entry.sha in blob_cache:
                head_files[path] = blob_cache[entry.sha]
            elif entry.sha in failed_blob_shas:
                skipped_files.append(path)
                failed_files.append(path)
                warnings.append(f"Skipped head file '{path}': {failed_blob_shas[entry.sha]}.")

        # Ensure relevant changed files missing from truncated/unavailable trees are fetched via contents API.
        content_fetch_errors = 0
        for cf in snapshot_changed_files:
            if cf.status != "added":
                base_target = cf.previous_path or cf.path
                if (
                    is_relevant_source_file(base_target)
                    and base_target not in base_files
                    and base_target not in skipped_files
                ):
                    try:
                        text, reason, byte_len = await self._fetch_content_at_ref(
                            clean_owner,
                            clean_repo,
                            base_target,
                            base_ref,
                            token=inst_token,
                            semaphore=semaphore,
                        )
                        if text is not None:
                            if total_fetched_bytes + byte_len > size_budget_bytes:
                                budget_exceeded = True
                                skipped_files.append(base_target)
                                failed_files.append(base_target)
                                warnings.append(
                                    f"Skipped base changed file '{base_target}': cumulative size budget exceeded."
                                )
                            else:
                                total_fetched_bytes += byte_len
                                base_files[base_target] = text
                        else:
                            skipped_files.append(base_target)
                            failed_files.append(base_target)
                            warnings.append(f"Skipped base changed file '{base_target}': {reason}.")
                    except GitHubError as exc:
                        content_fetch_errors += 1
                        skipped_files.append(base_target)
                        failed_files.append(base_target)
                        warnings.append(
                            f"Failed to retrieve base changed file '{base_target}': {exc.message}."
                        )

            if cf.status not in {"deleted", "removed"}:
                if (
                    is_relevant_source_file(cf.path)
                    and cf.path not in head_files
                    and cf.path not in skipped_files
                ):
                    try:
                        text, reason, byte_len = await self._fetch_content_at_ref(
                            clean_owner,
                            clean_repo,
                            cf.path,
                            head_ref,
                            token=inst_token,
                            semaphore=semaphore,
                        )
                        if text is not None:
                            if total_fetched_bytes + byte_len > size_budget_bytes:
                                budget_exceeded = True
                                skipped_files.append(cf.path)
                                failed_files.append(cf.path)
                                warnings.append(
                                    f"Skipped head changed file '{cf.path}': cumulative size budget exceeded."
                                )
                            else:
                                total_fetched_bytes += byte_len
                                head_files[cf.path] = text
                        else:
                            skipped_files.append(cf.path)
                            failed_files.append(cf.path)
                            warnings.append(f"Skipped head changed file '{cf.path}': {reason}.")
                    except GitHubError as exc:
                        content_fetch_errors += 1
                        skipped_files.append(cf.path)
                        failed_files.append(cf.path)
                        warnings.append(
                            f"Failed to retrieve head changed file '{cf.path}': {exc.message}."
                        )

        # Re-verify PR references before finalizing so snapshots never mix revisions.
        latest_pr = await self._pull_request_service.get_pull_request(
            clean_owner,
            clean_repo,
            pull_request_number,
            token=inst_token,
            resolve_merge_base=False,
        )
        references_stable = (
            latest_pr.base_sha == pr_info.base_sha and latest_pr.head_sha == pr_info.head_sha
        )
        if not references_stable:
            raise PullRequestConsistencyError(
                f"Pull request #{pull_request_number} references changed while generating snapshot.",
                detail="Base or head commit SHA changed between PR retrieval and snapshot completion.",
            )

        unique_paths = set(base_files.keys()) | set(head_files.keys())
        files_truncated = (
            files_result.truncated or base_files_truncated or head_files_truncated
        )
        base_complete = not (
            base_tree.truncated
            or base_files_truncated
            or budget_exceeded
            or content_fetch_errors > 0
            or bool(failed_blob_shas)
        )
        head_complete = not (
            (head_tree.truncated if head_tree else True)
            or head_files_truncated
            or head_tree_failed
            or budget_exceeded
            or content_fetch_errors > 0
            or bool(failed_blob_shas)
        )
        snapshot_complete = (
            base_complete
            and head_complete
            and not files_result.truncated
            and not tree_truncated
        )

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
