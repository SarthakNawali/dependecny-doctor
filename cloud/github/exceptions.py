"""Custom exceptions for GitHub API and authentication operations."""

from __future__ import annotations

from datetime import datetime


class GitHubError(Exception):
    """Base exception for all GitHub integration errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.detail = detail


class GitHubAuthenticationError(GitHubError):
    """Raised when GitHub App JWT, OAuth, or token authentication fails."""


class GitHubPermissionError(GitHubError):
    """Raised when the user or installation lacks permission for a resource."""


class GitHubNotFoundError(GitHubError):
    """Raised when a requested GitHub resource does not exist or is inaccessible."""


class GitHubBadRequestError(GitHubError):
    """Raised when GitHub rejects a malformed request (HTTP 400)."""


class GitHubValidationError(GitHubError):
    """Raised when GitHub rejects a semantically invalid request (HTTP 422)."""


class GitHubRateLimitError(GitHubError):
    """Raised when GitHub API primary or secondary rate limits are exceeded."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = 429,
        retry_after: int | None = None,
        reset_at: datetime | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message, status_code=status_code, detail=detail)
        self.retry_after = retry_after
        self.reset_at = reset_at


class GitHubServerError(GitHubError):
    """Raised when GitHub returns a 5xx server error."""


class GitHubTimeoutError(GitHubError):
    """Raised when an outbound request to GitHub times out."""


class GitHubNetworkError(GitHubError):
    """Raised when a network or TLS failure occurs while contacting GitHub."""


class GitHubInstallationError(GitHubError):
    """Raised when a GitHub App installation is invalid, suspended, or revoked."""


class PullRequestConsistencyError(GitHubError):
    """Raised when pull request references change during multi-step retrieval."""

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message, status_code=409, detail=detail)
