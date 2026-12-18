"""Pydantic models for normalized GitHub resources and analysis snapshots."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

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


class PullRequestAuthor(BaseModel):
    """Normalized author metadata for a pull request."""

    id: int | None = None
    login: str
    avatar_url: str | None = None
    html_url: str | None = None
    type: str | None = None


class PullRequestReference(BaseModel):
    """Normalized base or head Git reference for a pull request."""

    ref: str
    sha: str
    repo_full_name: str | None = None
    repo_owner: str | None = None
    repo_name: str | None = None
    repo_private: bool | None = None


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


PullRequestChangedFile = ChangedFileInfo


class PullRequestSummary(BaseModel):
    """Lightweight pull request summary returned when listing pull requests."""

    number: int
    title: str
    state: str
    merged: bool = False
    draft: bool = False
    author: PullRequestAuthor | None = None
    author_login: str | None = None
    base: PullRequestReference
    head: PullRequestReference
    base_ref: str
    base_sha: str
    head_ref: str
    head_sha: str
    is_fork: bool = False
    html_url: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class PullRequestInfo(BaseModel):
    """Detailed normalized GitHub pull request metadata."""

    number: int
    title: str
    body: str | None = None
    state: str
    merged: bool = False
    draft: bool = False
    author: PullRequestAuthor | None = None
    author_login: str | None = None
    base: PullRequestReference | None = None
    head: PullRequestReference | None = None
    base_ref: str
    base_sha: str
    head_ref: str
    head_sha: str
    merge_base_sha: str | None = None
    merge_base_resolved: bool = False
    is_fork: bool = False
    head_repo_full_name: str | None = None
    base_repo_full_name: str | None = None
    commits_count: int | None = None
    changed_files_count: int | None = None
    additions: int | None = None
    deletions: int | None = None
    html_url: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    closed_at: str | None = None
    merged_at: str | None = None
    warnings: list[str] = Field(default_factory=list)


PullRequestDetails = PullRequestInfo


class PullRequestFilesResult(BaseModel):
    """Paginated PR changed files response with completeness indicators."""

    files: list[ChangedFileInfo] = Field(default_factory=list)
    truncated: bool = False
    duplicate_paths_detected: bool = False
    warnings: list[str] = Field(default_factory=list)


class PullRequestCommitsResult(BaseModel):
    """Paginated PR commits response with completeness indicators."""

    commits: list[PullRequestCommit] = Field(default_factory=list)
    truncated: bool = False
    warnings: list[str] = Field(default_factory=list)


class PullRequestDiffResult(BaseModel):
    """Normalized pull request diff combining commit references and changed files."""

    repository: str
    pull_request_number: int
    target_base_ref: str
    base_ref: str | None = None
    head_ref: str
    merge_base_resolved: bool
    references_stable: bool
    files: list[ChangedFileInfo] = Field(default_factory=list)
    total_additions: int = 0
    total_deletions: int = 0
    total_changes: int = 0
    truncated: bool = False
    warnings: list[str] = Field(default_factory=list)


class PullRequestValidationResult(BaseModel):
    """Validation report verifying PR integrity, completeness, and consistency."""

    valid: bool
    repository: str
    pull_request_number: int
    state: str
    draft: bool = False
    merged: bool = False
    is_fork: bool = False
    target_base_ref: str
    base_ref: str | None = None
    head_ref: str
    changed_files_complete: bool
    commits_complete: bool
    merge_base_resolved: bool
    references_stable: bool
    duplicate_paths_detected: bool = False
    missing_patches: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class PullRequestAnalysisHeader(BaseModel):
    """Pull request header block in the normalized intermediate analysis contract."""

    title: str
    state: str
    draft: bool = False
    base_branch: str
    head_branch: str
    author: str | None = None


class PullRequestAnalysisSummary(BaseModel):
    """Counts summary block in the normalized intermediate analysis contract."""

    changed_files: int = 0
    additions: int = 0
    deletions: int = 0
    commits: int = 0


class PullRequestAnalysisChangedFile(BaseModel):
    """Changed file entry in the normalized intermediate analysis contract."""

    path: str
    previous_path: str | None = None
    status: str
    additions: int = 0
    deletions: int = 0
    patch: str | None = None
    patch_available: bool = True


class PullRequestAnalysisMetadata(BaseModel):
    """Validation and completeness metadata for intermediate PR analysis input."""

    changed_files_complete: bool
    commits_complete: bool
    merge_base_resolved: bool
    references_stable: bool
    warnings: list[str] = Field(default_factory=list)


class PullRequestAnalysisInput(BaseModel):
    """Normalized intermediate PR contract prior to full repository snapshot retrieval."""

    source: Literal["github"] = "github"
    repository: str
    pull_request_number: int
    pull_request: PullRequestAnalysisHeader
    target_base_ref: str
    base_ref: str | None = None
    head_ref: str
    summary: PullRequestAnalysisSummary
    changed_files: list[PullRequestAnalysisChangedFile] = Field(default_factory=list)
    metadata: PullRequestAnalysisMetadata


class SnapshotRequest(BaseModel):
    """Request payload for creating a GitHub pull request source snapshot."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "owner": "octocat",
                "repository": "demo-repo",
                "pull_request_number": 1,
            }
        },
    )

    installation_id: int | None = Field(default=None, gt=0)
    owner: str = Field(min_length=1, max_length=100)
    repository: str = Field(min_length=1, max_length=100)
    pull_request_number: int = Field(gt=0)
    allow_target_base_fallback: bool = False

    @field_validator("owner")
    @classmethod
    def _validate_owner(cls, value: str) -> str:
        return validate_github_identifier(value, kind="owner")

    @field_validator("repository")
    @classmethod
    def _validate_repository(cls, value: str) -> str:
        return validate_github_identifier(value, kind="repository")


class AnalyzePullRequestRequest(BaseModel):
    """Request payload for generating a GitHub PR snapshot and running static analysis."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "owner": "octocat",
                "repository": "demo-repo",
                "pull_request_number": 1,
            }
        },
    )

    installation_id: int | None = Field(default=None, gt=0)
    owner: str = Field(min_length=1, max_length=100)
    repository: str = Field(min_length=1, max_length=100)
    pull_request_number: int = Field(gt=0)
    focus: str | None = Field(default=None, min_length=1, max_length=500)
    allow_target_base_fallback: bool = False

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


class SnapshotDiagnostics(BaseModel):
    """Detailed operational metrics and exclusion diagnostics for snapshot builds."""

    installation_id: int
    pull_request_title: str = ""
    base_tree_entry_count: int = 0
    head_tree_entry_count: int = 0
    base_snapshot_complete: bool = True
    head_snapshot_complete: bool = True
    changed_files_complete: bool = True
    references_stable: bool = True
    excluded_file_count: int = 0
    excluded_files: list[str] = Field(default_factory=list)
    excluded_non_source_changed_files: list[str] = Field(default_factory=list)
    failed_file_count: int = 0
    failed_files: list[str] = Field(default_factory=list)
    downloaded_bytes: int = 0
    blob_reuse_count: int = 0
    duration_seconds: float = 0.0


class SnapshotBuildResult(BaseModel):
    """Combined snapshot payload and operational diagnostics."""

    snapshot: RepositorySnapshot
    diagnostics: SnapshotDiagnostics
