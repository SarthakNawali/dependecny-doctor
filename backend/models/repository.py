from typing import Literal

from pydantic import BaseModel

from backend.models.change import ChangedFile


class SnapshotMetadata(BaseModel):
    total_files: int
    base_files_count: int
    head_files_count: int
    changed_files_count: int
    snapshot_complete: bool
    comparison_mode: Literal["working_tree"] = "working_tree"
    warnings: list[str]
    skipped_files: list[str]


class LocalSnapshot(BaseModel):
    source: Literal["local"] = "local"
    repository: str
    base_ref: str
    head_ref: Literal["WORKTREE"] = "WORKTREE"
    base_files: dict[str, str]
    index_files: dict[str, str]
    head_files: dict[str, str]
    changed_files: list[ChangedFile]
    staged: list[ChangedFile]
    unstaged: list[ChangedFile]
    untracked: list[ChangedFile]
    metadata: SnapshotMetadata
