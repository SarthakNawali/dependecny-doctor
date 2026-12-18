"""Snapshot completeness, consistency, and core-engine schema validation."""

from __future__ import annotations

from dataclasses import dataclass, field

from cloud.config import Settings, get_settings
from cloud.github.exceptions import GitHubValidationError
from cloud.github.models import RepositorySnapshot
from cloud.utils.security import sanitize_repo_path

ALLOWED_CORE_CHANGE_STATUSES: frozenset[str] = frozenset(
    {"added", "modified", "renamed", "deleted", "removed", "copied", "changed", "unchanged"}
)


@dataclass(slots=True)
class SnapshotValidationReport:
    """Validation outcome for a generated RepositorySnapshot."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class SnapshotValidationError(GitHubValidationError):
    """Raised when a generated snapshot fails structural or completeness invariants."""


class SnapshotValidator:
    """Validates RepositorySnapshot invariants and Developer 1 core-engine compatibility."""

    def __init__(self, *, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @staticmethod
    def _validate_refs_and_counts(
        snapshot: RepositorySnapshot,
        *,
        references_stable: bool,
        errors: list[str],
    ) -> None:
        if not snapshot.base_ref.strip():
            errors.append("Snapshot is missing base_ref.")
        if not snapshot.head_ref.strip():
            errors.append("Snapshot is missing head_ref.")
        if not snapshot.target_base_ref.strip():
            errors.append("Snapshot is missing target_base_ref.")
        if not references_stable:
            errors.append("Pull request base/head references changed during snapshot retrieval.")

        meta = snapshot.metadata
        checks = (
            ("base_files_count", meta.base_files_count, len(snapshot.base_files)),
            ("head_files_count", meta.head_files_count, len(snapshot.head_files)),
            ("changed_files_count", meta.changed_files_count, len(snapshot.changed_files)),
            (
                "total_files",
                meta.total_files,
                len(snapshot.base_files.keys() | snapshot.head_files.keys()),
            ),
        )
        for label, actual, expected in checks:
            if actual != expected:
                errors.append(f"{label} ({actual}) != expected count ({expected}).")

        if meta.snapshot_complete and (meta.tree_truncated or meta.files_truncated):
            errors.append("Truncated snapshots cannot be marked snapshot_complete=True.")

    def _validate_file_map(
        self,
        mapping_name: str,
        files_map: dict[str, str],
        errors: list[str],
    ) -> None:
        if len(files_map) > self._settings.MAX_SOURCE_FILES:
            errors.append(
                f"{mapping_name} count ({len(files_map)}) exceeds MAX_SOURCE_FILES ({self._settings.MAX_SOURCE_FILES})."
            )
        for path, content in files_map.items():
            try:
                normalized = sanitize_repo_path(path)
            except ValueError as exc:
                errors.append(f"Unsafe path in {mapping_name}: {exc}")
                continue
            if normalized != path:
                errors.append(f"Non-normalized path '{path}' in {mapping_name}.")
            if "\x00" in content:
                errors.append(f"Binary null byte detected in {mapping_name}['{path}'].")

    @staticmethod
    def _validate_modified_file(
        cf,
        *,
        snapshot: RepositorySnapshot,
        warnings: list[str],
    ) -> None:
        old_path = cf.previous_path or cf.path
        skipped = snapshot.metadata.skipped_files
        if old_path not in snapshot.base_files and old_path not in skipped:
            warnings.append(f"Modified file '{cf.path}' missing from base_files.")
        if cf.path not in snapshot.head_files and cf.path not in skipped:
            warnings.append(f"Modified file '{cf.path}' missing from head_files.")

    @classmethod
    def _validate_single_changed_file(
        cls,
        cf,
        *,
        snapshot: RepositorySnapshot,
        seen_changed_paths: set[str],
        errors: list[str],
        warnings: list[str],
    ) -> None:
        if cf.path in seen_changed_paths:
            errors.append(f"Duplicate changed_files path '{cf.path}'.")
        seen_changed_paths.add(cf.path)

        if cf.status not in ALLOWED_CORE_CHANGE_STATUSES:
            errors.append(f"Unsupported changed_files status '{cf.status}' for '{cf.path}'.")
        if cf.status == "renamed" and (not cf.previous_path or cf.previous_path == cf.path):
            errors.append(f"Renamed file '{cf.path}' must include a distinct previous_path.")
        if cf.status == "added" and cf.path in snapshot.base_files:
            warnings.append(f"Added file '{cf.path}' also appeared in base_files.")
        if cf.status in {"deleted", "removed"} and cf.path in snapshot.head_files:
            errors.append(f"Deleted file '{cf.path}' must not appear in head_files.")
        if cf.status == "modified":
            cls._validate_modified_file(cf, snapshot=snapshot, warnings=warnings)

    @classmethod
    def _validate_changed_files(
        cls,
        snapshot: RepositorySnapshot,
        *,
        errors: list[str],
        warnings: list[str],
    ) -> None:
        seen_changed_paths: set[str] = set()
        for cf in snapshot.changed_files:
            cls._validate_single_changed_file(
                cf,
                snapshot=snapshot,
                seen_changed_paths=seen_changed_paths,
                errors=errors,
                warnings=warnings,
            )

    def validate(
        self,
        snapshot: RepositorySnapshot,
        *,
        require_complete: bool = False,
        references_stable: bool = True,
    ) -> SnapshotValidationReport:
        """Validate snapshot refs, paths, counts, changed files, and completeness rules."""
        errors: list[str] = []
        warnings: list[str] = list(snapshot.metadata.warnings)

        self._validate_refs_and_counts(snapshot, references_stable=references_stable, errors=errors)
        self._validate_file_map("base_files", snapshot.base_files, errors)
        self._validate_file_map("head_files", snapshot.head_files, errors)
        self._validate_changed_files(snapshot, errors=errors, warnings=warnings)

        if require_complete and not snapshot.metadata.snapshot_complete:
            errors.append("Snapshot is incomplete and cannot be marked complete for strict analysis.")

        return SnapshotValidationReport(
            valid=len(errors) == 0,
            errors=errors,
            warnings=list(dict.fromkeys(warnings)),
        )
