"""Unit tests for the reusable async GitHubAPIClient."""

from __future__ import annotations

import httpx
import pytest

from cloud.config import Settings
from cloud.github.exceptions import (
    GitHubAuthenticationError,
    GitHubBadRequestError,
    GitHubNotFoundError,
    GitHubPermissionError,
    GitHubRateLimitError,
    GitHubServerError,
    GitHubTimeoutError,
    GitHubValidationError,
)
from cloud.github.github_api import GitHubAPIClient


@pytest.mark.asyncio
async def test_pagination_follows_link_headers_and_respects_max_pages(test_settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params.get("page", "1")
        if page == "1":
            return httpx.Response(
                200,
                json=[{"id": 1}, {"id": 2}],
                headers={
                    "Link": '<https://api.github.com/user/repos?per_page=2&page=2>; rel="next"'
                },
            )
        if page == "2":
            return httpx.Response(
                200,
                json=[{"id": 3}],
                headers={
                    "Link": '<https://api.github.com/user/repos?per_page=2&page=3>; rel="next"'
                },
            )
        return httpx.Response(200, json=[{"id": 4}])

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler)
    ) as client:
        full = await client.paginate("/user/repos", token="ghu_test", per_page=2, max_pages=5)
        assert [item["id"] for item in full.items] == [1, 2, 3, 4]
        assert full.truncated is False

        capped = await client.paginate("/user/repos", token="ghu_test", per_page=2, max_pages=2)
        assert [item["id"] for item in capped.items] == [1, 2, 3]
        assert capped.truncated is True
        assert capped.warnings


@pytest.mark.asyncio
async def test_error_mapping_and_rate_limits(test_settings: Settings) -> None:
    responses = [
        httpx.Response(400, json={"message": "Bad Request"}),
        httpx.Response(401, json={"message": "Bad credentials"}),
        httpx.Response(403, json={"message": "Resource not accessible by integration"}),
        httpx.Response(
            403,
            json={"message": "API rate limit exceeded"},
            headers={"X-RateLimit-Remaining": "0", "Retry-After": "60"},
        ),
        httpx.Response(404, json={"message": "Not Found"}),
        httpx.Response(422, json={"message": "Validation Failed"}),
        httpx.Response(429, json={"message": "Too Many Requests"}, headers={"Retry-After": "30"}),
    ]
    idx = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal idx
        resp = responses[idx]
        idx += 1
        return resp

    async with GitHubAPIClient(
        settings=test_settings,
        transport=httpx.MockTransport(handler),
        max_retries=1,
        max_retry_wait_seconds=1.0,
    ) as client:
        with pytest.raises(GitHubBadRequestError):
            await client.get("/a")
        with pytest.raises(GitHubAuthenticationError):
            await client.get("/b")
        with pytest.raises(GitHubPermissionError):
            await client.get("/c")
        with pytest.raises(GitHubRateLimitError) as rl_403:
            await client.get("/d")
        assert rl_403.value.retry_after == 60
        with pytest.raises(GitHubNotFoundError):
            await client.get("/e")
        with pytest.raises(GitHubValidationError):
            await client.get("/f")
        with pytest.raises(GitHubRateLimitError) as rl_429:
            await client.get("/g")
        assert rl_429.value.retry_after == 30


@pytest.mark.asyncio
async def test_retries_only_idempotent_requests_on_5xx_and_timeout(test_settings: Settings) -> None:
    get_calls = 0
    post_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal get_calls, post_calls
        if request.method == "GET":
            get_calls += 1
            if get_calls == 1:
                return httpx.Response(503, json={"message": "Service Unavailable"})
            return httpx.Response(200, json={"ok": True})
        post_calls += 1
        return httpx.Response(503, json={"message": "Service Unavailable"})

    async with GitHubAPIClient(
        settings=test_settings,
        transport=httpx.MockTransport(handler),
        max_retries=2,
        max_retry_wait_seconds=0.01,
    ) as client:
        data = await client.get("/zen")
        assert data == {"ok": True}
        assert get_calls == 2

        with pytest.raises(GitHubServerError):
            await client.post("/non-idempotent", json_body={"x": 1})
        assert post_calls == 1


@pytest.mark.asyncio
async def test_timeout_raises_github_timeout_error(test_settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    async with GitHubAPIClient(
        settings=test_settings,
        transport=httpx.MockTransport(handler),
        max_retries=1,
        max_retry_wait_seconds=0.01,
    ) as client:
        with pytest.raises(GitHubTimeoutError):
            await client.get("/slow")


@pytest.mark.asyncio
async def test_blocks_untrusted_hosts_and_strips_auth_on_cross_host_redirect(
    test_settings: Settings,
) -> None:
    observed_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        observed_headers.append(dict(request.headers))
        if request.url.host == "api.github.com":
            return httpx.Response(
                302,
                headers={"Location": "https://objects.githubusercontent.com/archive/blob"},
            )
        return httpx.Response(200, json={"downloaded": True})

    async with GitHubAPIClient(
        settings=test_settings,
        transport=httpx.MockTransport(handler),
        max_retries=1,
    ) as client:
        with pytest.raises(ValueError, match="Untrusted outbound host"):
            await client.get("https://evil.example.com/steal")

        result = await client.get("/repos/octo/demo/zipball", token="secret-token")
        assert result == {"downloaded": True}
        assert "authorization" in {k.lower() for k in observed_headers[0]}
        assert "authorization" not in {k.lower() for k in observed_headers[1]}
