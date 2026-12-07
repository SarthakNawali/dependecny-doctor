"""Unit tests for InstallationTokenManager caching, concurrency, and error handling."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from cloud.config import Settings
from cloud.github.exceptions import GitHubInstallationError
from cloud.github.github_api import GitHubAPIClient
from cloud.github.github_auth import GitHubAppAuth
from cloud.github.token_manager import InstallationTokenManager


@pytest.mark.asyncio
async def test_installation_token_generation_and_caching(test_settings: Settings) -> None:
    calls = 0
    expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat().replace("+00:00", "Z")

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.method == "POST"
        assert request.url.path == "/app/installations/123456/access_tokens"
        assert request.headers["Authorization"].startswith("Bearer ")
        return httpx.Response(
            201,
            json={
                "token": f"ghs_inst_token_{calls}",
                "expires_at": expires,
                "permissions": {"contents": "read", "pull_requests": "read"},
            },
        )

    transport = httpx.MockTransport(handler)
    async with GitHubAPIClient(settings=test_settings, transport=transport) as api_client:
        manager = InstallationTokenManager(
            app_auth=GitHubAppAuth(settings=test_settings),
            api_client=api_client,
        )

        token1 = await manager.get_token(123456)
        token2 = await manager.get_token(123456)
        assert token1 == "ghs_inst_token_1"
        assert token2 == token1
        assert calls == 1

        # Separate permission scopes must maintain separate cache entries
        scoped_token = await manager.get_token(123456, permissions={"contents": "read"})
        assert scoped_token == "ghs_inst_token_2"
        assert calls == 2

        # Invalidation forces a new fetch
        manager.invalidate_token(123456)
        refreshed = await manager.get_token(123456)
        assert refreshed == "ghs_inst_token_3"
        assert calls == 3


@pytest.mark.asyncio
async def test_installation_token_refreshes_when_expiring_soon(test_settings: Settings) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        # First token expires in 30s (inside 120s refresh buffer), second in 1 hour
        delta = timedelta(seconds=30) if calls == 1 else timedelta(hours=1)
        expires = (datetime.now(timezone.utc) + delta).isoformat().replace("+00:00", "Z")
        return httpx.Response(201, json={"token": f"ghs_tok_{calls}", "expires_at": expires})

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler)
    ) as api_client:
        manager = InstallationTokenManager(
            app_auth=GitHubAppAuth(settings=test_settings),
            api_client=api_client,
            refresh_buffer_seconds=120,
        )
        first = await manager.get_token(42)
        second = await manager.get_token(42)
        assert first == "ghs_tok_1"
        assert second == "ghs_tok_2"
        assert calls == 2


@pytest.mark.asyncio
async def test_concurrent_token_refresh_coalesces_requests(test_settings: Settings) -> None:
    calls = 0
    expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat().replace("+00:00", "Z")

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.02)
        return httpx.Response(201, json={"token": "ghs_shared_token", "expires_at": expires})

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler)
    ) as api_client:
        manager = InstallationTokenManager(
            app_auth=GitHubAppAuth(settings=test_settings),
            api_client=api_client,
        )
        results = await asyncio.gather(*(manager.get_token(777) for _ in range(10)))
        assert all(tok == "ghs_shared_token" for tok in results)
        assert calls == 1


@pytest.mark.asyncio
async def test_revoked_or_missing_installation_raises_error(test_settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Not Found"})

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler)
    ) as api_client:
        manager = InstallationTokenManager(
            app_auth=GitHubAppAuth(settings=test_settings),
            api_client=api_client,
        )
        with pytest.raises(GitHubInstallationError, match="invalid, suspended, or revoked"):
            await manager.get_token(999999)
