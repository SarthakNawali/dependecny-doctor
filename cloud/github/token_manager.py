"""In-memory installation access token caching and refresh manager."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from cloud.github.exceptions import (
    GitHubError,
    GitHubInstallationError,
    GitHubNotFoundError,
    GitHubPermissionError,
)
from cloud.github.github_api import GitHubAPIClient
from cloud.github.github_auth import GitHubAppAuth
from cloud.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_REFRESH_BUFFER_SECONDS = 120


@dataclass(slots=True)
class _CachedInstallationToken:
    token: str
    expires_at: datetime
    permissions: dict[str, str]


_CacheKey = tuple[int, tuple[tuple[str, str], ...] | None, tuple[str, ...] | None]


def _parse_github_timestamp(raw: str) -> datetime:
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class InstallationTokenManager:
    """Generates, caches, and refreshes GitHub App installation access tokens."""

    def __init__(
        self,
        *,
        app_auth: GitHubAppAuth,
        api_client: GitHubAPIClient,
        refresh_buffer_seconds: int = DEFAULT_REFRESH_BUFFER_SECONDS,
    ) -> None:
        self._app_auth = app_auth
        self._api_client = api_client
        self._refresh_buffer = timedelta(seconds=max(0, refresh_buffer_seconds))
        self._cache: dict[_CacheKey, _CachedInstallationToken] = {}
        self._locks: dict[_CacheKey, asyncio.Lock] = {}
        self._registry_lock = asyncio.Lock()

    @staticmethod
    def _make_cache_key(
        installation_id: int,
        permissions: dict[str, str] | None = None,
        repositories: list[str] | None = None,
    ) -> _CacheKey:
        if installation_id <= 0:
            raise ValueError("installation_id must be a positive integer.")
        perm_key = tuple(sorted(permissions.items())) if permissions else None
        repo_key = tuple(sorted(repositories)) if repositories else None
        return (installation_id, perm_key, repo_key)

    async def _get_key_lock(self, key: _CacheKey) -> asyncio.Lock:
        async with self._registry_lock:
            lock = self._locks.get(key)
            if lock is None:
                lock = asyncio.Lock()
                self._locks[key] = lock
            return lock

    def _is_valid(self, cached: _CachedInstallationToken) -> bool:
        now = datetime.now(timezone.utc)
        return (cached.expires_at - self._refresh_buffer) > now

    async def get_token(
        self,
        installation_id: int,
        *,
        permissions: dict[str, str] | None = None,
        repositories: list[str] | None = None,
    ) -> str:
        """Return a valid cached installation access token or request a new one."""
        key = self._make_cache_key(installation_id, permissions, repositories)
        cached = self._cache.get(key)
        if cached is not None and self._is_valid(cached):
            return cached.token

        lock = await self._get_key_lock(key)
        async with lock:
            # Double-check after acquiring the per-installation lock to coalesce concurrent refreshes.
            cached = self._cache.get(key)
            if cached is not None and self._is_valid(cached):
                return cached.token
            return await self._fetch_and_cache_token(
                key,
                installation_id=installation_id,
                permissions=permissions,
                repositories=repositories,
            )

    async def refresh_token(
        self,
        installation_id: int,
        *,
        permissions: dict[str, str] | None = None,
        repositories: list[str] | None = None,
    ) -> str:
        """Force-refresh an installation access token."""
        key = self._make_cache_key(installation_id, permissions, repositories)
        lock = await self._get_key_lock(key)
        async with lock:
            return await self._fetch_and_cache_token(
                key,
                installation_id=installation_id,
                permissions=permissions,
                repositories=repositories,
            )

    async def _fetch_and_cache_token(
        self,
        key: _CacheKey,
        *,
        installation_id: int,
        permissions: dict[str, str] | None,
        repositories: list[str] | None,
    ) -> str:
        jwt_token = self._app_auth.generate_jwt()
        body: dict[str, object] = {}
        if permissions:
            body["permissions"] = permissions
        if repositories:
            body["repositories"] = repositories

        try:
            payload = await self._api_client.post(
                f"/app/installations/{installation_id}/access_tokens",
                token=jwt_token,
                json_body=body or None,
                idempotent=False,
            )
        except (GitHubNotFoundError, GitHubPermissionError) as exc:
            self._cache.pop(key, None)
            raise GitHubInstallationError(
                f"GitHub App installation {installation_id} is invalid, suspended, or revoked.",
                status_code=exc.status_code,
                detail=exc.detail,
            ) from exc
        except GitHubError:
            self._cache.pop(key, None)
            raise

        if not isinstance(payload, dict) or not payload.get("token") or not payload.get("expires_at"):
            raise GitHubInstallationError(
                f"GitHub returned an incomplete installation token response for {installation_id}."
            )

        expires_at = _parse_github_timestamp(str(payload["expires_at"]))
        token = str(payload["token"])
        granted_permissions = (
            payload.get("permissions") if isinstance(payload.get("permissions"), dict) else {}
        )
        self._cache[key] = _CachedInstallationToken(
            token=token,
            expires_at=expires_at,
            permissions={str(k): str(v) for k, v in granted_permissions.items()},
        )
        logger.info(
            "Issued GitHub installation access token for installation_id=%s expires_at=%s",
            installation_id,
            expires_at.isoformat(),
        )
        return token

    def invalidate_token(
        self,
        installation_id: int,
        *,
        permissions: dict[str, str] | None = None,
        repositories: list[str] | None = None,
    ) -> None:
        """Invalidate cached token(s) for an installation."""
        if permissions is not None or repositories is not None:
            key = self._make_cache_key(installation_id, permissions, repositories)
            self._cache.pop(key, None)
            return

        matching_keys = [k for k in self._cache if k[0] == installation_id]
        for key in matching_keys:
            self._cache.pop(key, None)
