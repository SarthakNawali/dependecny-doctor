"""Pydantic models for normalized GitHub resources and analysis snapshots."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from cloud.utils.security import validate_github_identifier


class GitHubUserInfo(BaseModel):
    """Normalized authenticated GitHub user profile."""

    id: int
    login: str
    name: str | None = None
    email: str | None = None
    avatar_url: str | None = None
    html_url: str | None = None


class InstallationAccount(BaseModel):
    """GitHub user or organization account owning an installation."""

    id: int
    login: str
    type: str
    avatar_url: str | None = None
    html_url: str | None = None


class InstallationInfo(BaseModel):
    """Normalized GitHub App installation metadata."""

    id: int
    app_id: int | None = None
    target_type: str
    account: InstallationAccount
    repository_selection: str
    permissions: dict[str, str] = Field(default_factory=dict)
    suspended_at: str | None = None
    is_suspended: bool = False
    html_url: str | None = None


class RepositoryInfo(BaseModel):
    """Normalized GitHub repository information."""

    id: int
    name: str
    full_name: str
    owner: str
    private: bool
    default_branch: str
    description: str | None = None
    language: str | None = None
    html_url: str
    size_kb: int | None = None
    archived: bool = False


class BranchInfo(BaseModel):
    """Normalized GitHub repository branch information."""

    name: str
    commit_sha: str
    protected: bool = False


class TreeEntry(BaseModel):
    """Normalized entry from a GitHub Git Tree response."""

    path: str
    mode: str
    type: str
    sha: str
    size: int | None = None


class RepositoryTree(BaseModel):
    """Normalized GitHub Git Tree with truncation metadata."""

    sha: str
    truncated: bool = False
    entries: list[TreeEntry] = Field(default_factory=list)


class PullRequestCommit(BaseModel):
    """Normalized commit belonging to a pull request."""

    sha: str
    message: str
    author_name: str | None = None
    author_login: str | None = None
    authored_at: str | None = None
    html_url: str | None = None


class ChangedFileInfo(BaseModel):
    """Normalized file changed in a pull request."""

    path: str
    previous_path: str | None = None
    status: str
    additions: int = 0
    deletions: int = 0
    changes: int = 0
    patch: str | None = None
    sha: str | None = None
    patch_available: bool = True


class PullRequestInfo(BaseModel):
    """Normalized GitHub pull request metadata."""

    number: int
    title: str
    state: str
    merged: bool = False
    draft: bool = False
    author_login: str | None = None
    base_ref: str
    base_sha: str
    head_ref: str
    head_sha: str
    merge_base_sha: str | None = None
    is_fork: bool = False
    head_repo_full_name: str | None = None
    base_repo_full_name: str | None = None
    commits_count: int | None = None
    changed_files_count: int | None = None
    html_url: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    warnings: list[str] = Field(default_factory=list)


class PullRequestFilesResult(BaseModel):
    """Paginated PR changed files response with completeness indicators."""

    files: list[ChangedFileInfo] = Field(default_factory=list)
    truncated: bool = False
    warnings: list[str] = Field(default_factory=list)


class PullRequestCommitsResult(BaseModel):
    """Paginated PR commits response with completeness indicators."""

    commits: list[PullRequestCommit] = Field(default_factory=list)
    truncated: bool = False
    warnings: list[str] = Field(default_factory=list)


class SnapshotRequest(BaseModel):
    """Request payload for creating a GitHub pull request source snapshot."""

    installation_id: int = Field(gt=0)
    owner: str = Field(min_length=1, max_length=100)
    repository: str = Field(min_length=1, max_length=100)
    pull_request_number: int = Field(gt=0)

    @field_validator("owner")
    @classmethod
    def _validate_owner(cls, value: str) -> str:
        return validate_github_identifier(value, kind="owner")

    @field_validator("repository")
    @classmethod
    def _validate_repository(cls, value: str) -> str:
        return validate_github_identifier(value, kind="repository")


class SnapshotChangedFile(BaseModel):
    """Normalized changed file entry within the common analysis input contract."""

    path: str
    status: str
    previous_path: str | None = None
    additions: int = 0
    deletions: int = 0
    patch: str | None = None
    patch_available: bool = True


class SnapshotMetadata(BaseModel):
    """Completeness and diagnostic metadata for a repository snapshot."""

    total_files: int
    base_files_count: int
    head_files_count: int
    changed_files_count: int
    snapshot_complete: bool
    comparison_mode: Literal["merge_base", "target_base_fallback"] = "merge_base"
    warnings: list[str] = Field(default_factory=list)
    skipped_files: list[str] = Field(default_factory=list)
    repository_size_kb: int | None = None
    tree_truncated: bool = False
    files_truncated: bool = False


class RepositorySnapshot(BaseModel):
    """Common analysis input contract consumed by Developer 1's analysis engine."""

    source: Literal["github"] = "github"
    repository: str
    pull_request_number: int
    base_ref: str
    head_ref: str
    target_base_ref: str
    changed_files: list[SnapshotChangedFile] = Field(default_factory=list)
    base_files: dict[str, str] = Field(default_factory=dict)
    head_files: dict[str, str] = Field(default_factory=dict)
    metadata: SnapshotMetadata
