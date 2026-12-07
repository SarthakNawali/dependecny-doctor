"""GitHub integration services and models for Dependency Doctor."""

from cloud.github.exceptions import (
    GitHubAuthenticationError,
    GitHubBadRequestError,
    GitHubError,
    GitHubInstallationError,
    GitHubNetworkError,
    GitHubNotFoundError,
    GitHubPermissionError,
    GitHubRateLimitError,
    GitHubServerError,
    GitHubTimeoutError,
    GitHubValidationError,
)
from cloud.github.github_api import GitHubAPIClient, PaginatedResult
from cloud.github.github_auth import GitHubAppAuth
from cloud.github.installation import InstallationService
from cloud.github.models import (
    BranchInfo,
    ChangedFileInfo,
    GitHubUserInfo,
    InstallationAccount,
    InstallationInfo,
    PullRequestCommit,
    PullRequestCommitsResult,
    PullRequestFilesResult,
    PullRequestInfo,
    RepositoryInfo,
    RepositorySnapshot,
    RepositoryTree,
    SnapshotChangedFile,
    SnapshotMetadata,
    SnapshotRequest,
    TreeEntry,
)
from cloud.github.pull_requests import PullRequestService
from cloud.github.repositories import RepositoryService
from cloud.github.repository_fetcher import RepositoryFetcher, RepositorySizeLimitError
from cloud.github.token_manager import InstallationTokenManager

__all__ = [
    "BranchInfo",
    "ChangedFileInfo",
    "GitHubAPIClient",
    "GitHubAppAuth",
    "GitHubAuthenticationError",
    "GitHubBadRequestError",
    "GitHubError",
    "GitHubInstallationError",
    "GitHubNetworkError",
    "GitHubNotFoundError",
    "GitHubPermissionError",
    "GitHubRateLimitError",
    "GitHubServerError",
    "GitHubTimeoutError",
    "GitHubUserInfo",
    "GitHubValidationError",
    "InstallationAccount",
    "InstallationInfo",
    "InstallationService",
    "InstallationTokenManager",
    "PaginatedResult",
    "PullRequestCommit",
    "PullRequestCommitsResult",
    "PullRequestFilesResult",
    "PullRequestInfo",
    "PullRequestService",
    "RepositoryFetcher",
    "RepositoryInfo",
    "RepositoryService",
    "RepositorySizeLimitError",
    "RepositorySnapshot",
    "RepositoryTree",
    "SnapshotChangedFile",
    "SnapshotMetadata",
    "SnapshotRequest",
    "TreeEntry",
]
