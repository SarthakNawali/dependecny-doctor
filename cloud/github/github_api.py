"""Reusable asynchronous HTTPX client for the GitHub REST API."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from cloud.config import Settings, get_settings
from cloud.github.exceptions import (
    GitHubAuthenticationError,
    GitHubBadRequestError,
    GitHubError,
    GitHubNetworkError,
    GitHubNotFoundError,
    GitHubPermissionError,
    GitHubRateLimitError,
    GitHubServerError,
    GitHubTimeoutError,
    GitHubValidationError,
)
from cloud.utils.logger import get_logger
from cloud.utils.security import validate_github_url

logger = get_logger(__name__)

_LINK_NEXT_RE = re.compile(r'<([^>]+)>\s*;\s*rel="next"')
_TRANSIENT_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


@dataclass(slots=True)
class PaginatedResult:
    """Result returned from paginated GitHub API calls."""

    items: list[Any]
    truncated: bool = False
    pages_fetched: int = 0
    warnings: list[str] = field(default_factory=list)


def _extract_next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    match = _LINK_NEXT_RE.search(link_header)
    return match.group(1) if match else None


def _parse_retry_after(headers: httpx.Headers) -> int | None:
    raw = headers.get("Retry-After")
    if raw:
        try:
            return max(0, int(raw.strip()))
        except ValueError:
            return None
    return None


def _parse_rate_limit_reset(headers: httpx.Headers) -> datetime | None:
    raw = headers.get("X-RateLimit-Reset")
    if raw:
        try:
            return datetime.fromtimestamp(int(raw.strip()), tz=timezone.utc)
        except (ValueError, OSError):
            return None
    return None


class GitHubAPIClient:
    """Async GitHub REST API client with pooling, rate-limit handling, and bounded retries."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
        max_retries: int = 2,
        max_retry_wait_seconds: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._base_url = (base_url or self._settings.GITHUB_API_URL).rstrip("/")
        self._allowed_hosts = self._settings.get_allowed_github_hosts()
        validate_github_url(self._base_url, self._allowed_hosts, require_https=True)

        self._timeout = timeout if timeout is not None else self._settings.GITHUB_REQUEST_TIMEOUT
        self._max_retries = max(0, max_retries)
        self._max_retry_wait_seconds = max(0.0, max_retry_wait_seconds)
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._client_lock = asyncio.Lock()

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is not None and not self._client.is_closed:
            return self._client
        async with self._client_lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.AsyncClient(
                    timeout=httpx.Timeout(self._timeout),
                    limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
                    follow_redirects=False,
                    transport=self._transport,
                )
        return self._client

    async def close(self) -> None:
        """Close the underlying HTTPX client and release connections."""
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def __aenter__(self) -> GitHubAPIClient:
        await self._get_client()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    def _build_url(self, path_or_url: str) -> str:
        if path_or_url.startswith(("http://", "https://")):
            return validate_github_url(path_or_url, self._allowed_hosts, require_https=True)
        normalized_path = path_or_url if path_or_url.startswith("/") else f"/{path_or_url}"
        full_url = f"{self._base_url}{normalized_path}"
        return validate_github_url(full_url, self._allowed_hosts, require_https=True)

    def _build_headers(
        self,
        *,
        token: str | None = None,
        extra_headers: dict[str, str] | None = None,
        accept: str | None = None,
    ) -> dict[str, str]:
        headers = {
            "Accept": accept or "application/vnd.github+json",
            "X-GitHub-Api-Version": self._settings.GITHUB_API_VERSION,
            "User-Agent": "Dependency-Doctor/1.0",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def _map_error_response(self, response: httpx.Response) -> GitHubError:
        status = response.status_code
        detail: str | None = None
        try:
            payload = response.json()
            if isinstance(payload, dict):
                detail = str(payload.get("message") or "")
        except Exception:
            detail = None

        retry_after = _parse_retry_after(response.headers)
        reset_at = _parse_rate_limit_reset(response.headers)

        if status == 400:
            return GitHubBadRequestError(
                detail or "GitHub API rejected the request (400 Bad Request).",
                status_code=400,
                detail=detail,
            )
        if status == 401:
            return GitHubAuthenticationError(
                detail or "GitHub authentication failed or token expired (401 Unauthorized).",
                status_code=401,
                detail=detail,
            )
        if status == 403:
            remaining = response.headers.get("X-RateLimit-Remaining")
            is_rate_limit = (
                remaining == "0"
                or retry_after is not None
                or (detail is not None and "rate limit" in detail.lower())
            )
            if is_rate_limit:
                return GitHubRateLimitError(
                    detail or "GitHub API rate limit exceeded (403).",
                    status_code=403,
                    retry_after=retry_after,
                    reset_at=reset_at,
                    detail=detail,
                )
            return GitHubPermissionError(
                detail or "Insufficient GitHub permissions for this resource (403 Forbidden).",
                status_code=403,
                detail=detail,
            )
        if status == 404:
            return GitHubNotFoundError(
                detail or "Requested GitHub resource was not found (404 Not Found).",
                status_code=404,
                detail=detail,
            )
        if status == 422:
            return GitHubValidationError(
                detail or "GitHub API validation failed (422 Unprocessable Entity).",
                status_code=422,
                detail=detail,
            )
        if status == 429:
            return GitHubRateLimitError(
                detail or "GitHub API rate limit exceeded (429 Too Many Requests).",
                status_code=429,
                retry_after=retry_after,
                reset_at=reset_at,
                detail=detail,
            )
        if 500 <= status < 600:
            return GitHubServerError(
                detail or f"GitHub API server error ({status}).",
                status_code=status,
                detail=detail,
            )
        return GitHubError(
            detail or f"Unexpected GitHub API error ({status}).",
            status_code=status,
            detail=detail,
        )

    async def request_response(
        self,
        method: str,
        path_or_url: str,
        *,
        token: str | None = None,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        accept: str | None = None,
        idempotent: bool | None = None,
    ) -> httpx.Response:
        """Execute an HTTP request against GitHub with validation and bounded retries."""
        upper_method = method.upper()
        is_idempotent = idempotent if idempotent is not None else (upper_method in {"GET", "HEAD"})
        url = self._build_url(path_or_url)
        headers = self._build_headers(token=token, extra_headers=extra_headers, accept=accept)
        client = await self._get_client()

        attempts = (self._max_retries + 1) if is_idempotent else 1
        last_exc: GitHubError | None = None

        for attempt in range(attempts):
            try:
                response = await client.request(
                    upper_method,
                    url,
                    params=params,
                    json=json_body,
                    headers=headers,
                )
            except httpx.TimeoutException as exc:
                last_exc = GitHubTimeoutError(f"GitHub API request timed out for {urlparse(url).path}.")
                if attempt + 1 < attempts:
                    await asyncio.sleep(min(0.5 * (2**attempt), self._max_retry_wait_seconds))
                    continue
                raise last_exc from exc
            except httpx.RequestError as exc:
                last_exc = GitHubNetworkError(
                    f"Network error communicating with GitHub API: {type(exc).__name__}"
                )
                if attempt + 1 < attempts:
                    await asyncio.sleep(min(0.5 * (2**attempt), self._max_retry_wait_seconds))
                    continue
                raise last_exc from exc

            # Handle explicit redirects safely without leaking Authorization to untrusted hosts.
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("Location")
                if not location:
                    raise GitHubError(
                        f"GitHub returned redirect ({response.status_code}) without Location header.",
                        status_code=response.status_code,
                    )
                redirect_url = validate_github_url(
                    location, self._allowed_hosts, require_https=True
                )
                redirect_host = (urlparse(redirect_url).hostname or "").lower()
                api_host = (urlparse(self._base_url).hostname or "").lower()
                redirect_headers = dict(headers)
                if redirect_host != api_host:
                    redirect_headers.pop("Authorization", None)
                url = redirect_url
                headers = redirect_headers
                params = None
                if attempt + 1 < attempts:
                    continue
                # Perform one final redirected request without forwarding auth cross-host.
                response = await client.request(
                    upper_method,
                    url,
                    json=json_body,
                    headers=headers,
                )

            if 200 <= response.status_code < 300:
                return response

            mapped_error = self._map_error_response(response)
            if (
                is_idempotent
                and response.status_code in _TRANSIENT_STATUS_CODES
                and attempt + 1 < attempts
            ):
                wait_seconds = min(0.5 * (2**attempt), self._max_retry_wait_seconds)
                if isinstance(mapped_error, GitHubRateLimitError) and mapped_error.retry_after is not None:
                    if mapped_error.retry_after > self._max_retry_wait_seconds:
                        raise mapped_error
                    wait_seconds = float(mapped_error.retry_after)
                await asyncio.sleep(wait_seconds)
                continue

            raise mapped_error

        if last_exc is not None:
            raise last_exc
        raise GitHubError("GitHub API request failed after retries.")

    async def get(
        self,
        path_or_url: str,
        *,
        token: str | None = None,
        params: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        accept: str | None = None,
    ) -> Any:
        """Perform an authenticated GET request and return parsed JSON."""
        response = await self.request_response(
            "GET",
            path_or_url,
            token=token,
            params=params,
            extra_headers=extra_headers,
            accept=accept,
            idempotent=True,
        )
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def get_bytes(
        self,
        path_or_url: str,
        *,
        token: str | None = None,
        params: dict[str, Any] | None = None,
        accept: str = "application/vnd.github.raw+json",
    ) -> bytes:
        """Perform an authenticated GET request and return raw response bytes."""
        response = await self.request_response(
            "GET",
            path_or_url,
            token=token,
            params=params,
            accept=accept,
            idempotent=True,
        )
        return response.content

    async def post(
        self,
        path_or_url: str,
        *,
        token: str | None = None,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        accept: str | None = None,
        idempotent: bool = False,
    ) -> Any:
        """Perform an authenticated POST request and return parsed JSON."""
        response = await self.request_response(
            "POST",
            path_or_url,
            token=token,
            params=params,
            json_body=json_body,
            extra_headers=extra_headers,
            accept=accept,
            idempotent=idempotent,
        )
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def paginate(
        self,
        path: str,
        *,
        token: str | None = None,
        params: dict[str, Any] | None = None,
        per_page: int = 100,
        max_pages: int = 50,
        items_key: str | None = None,
    ) -> PaginatedResult:
        """Fetch paginated GitHub REST API resources using Link headers."""
        query = dict(params or {})
        query.setdefault("per_page", min(max(1, per_page), 100))

        items: list[Any] = []
        next_url: str | None = path
        current_params: dict[str, Any] | None = query
        pages_fetched = 0
        warnings: list[str] = []
        truncated = False

        while next_url is not None:
            if pages_fetched >= max_pages:
                truncated = True
                warnings.append(
                    f"Pagination stopped after {max_pages} pages for '{path}'; results may be incomplete."
                )
                break

            response = await self.request_response(
                "GET",
                next_url,
                token=token,
                params=current_params,
                idempotent=True,
            )
            pages_fetched += 1
            payload = response.json()

            if items_key:
                page_items = payload.get(items_key, []) if isinstance(payload, dict) else []
            elif isinstance(payload, list):
                page_items = payload
            elif isinstance(payload, dict):
                # Common GitHub envelope keys when items_key is omitted
                for candidate_key in ("repositories", "installations", "items", "files"):
                    if isinstance(payload.get(candidate_key), list):
                        page_items = payload[candidate_key]
                        break
                else:
                    page_items = []
            else:
                page_items = []

            items.extend(page_items)
            next_url = _extract_next_link(response.headers.get("Link"))
            # Query parameters are already encoded in GitHub's next Link URL.
            current_params = None

        return PaginatedResult(
            items=items,
            truncated=truncated,
            pages_fetched=pages_fetched,
            warnings=warnings,
        )
