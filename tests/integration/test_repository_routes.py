"""Integration tests for GitHub installation and repository routes."""

from __future__ import annotations

import httpx
import pytest

from cloud.config import Settings
from cloud.dependencies import ServiceContainer
from cloud.github.models import GitHubUserInfo
from cloud.main import create_app


@pytest.mark.asyncio
async def test_repository_routes_authorization_and_listing(test_settings: Settings) -> None:
    def api_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/user/installations":
            return httpx.Response(
                200,
                json={
                    "installations": [
                        {
                            "id": 100,
                            "target_type": "User",
                            "repository_selection": "selected",
                            "account": {"id": 1, "login": "alice", "type": "User"},
                        }
                    ]
                },
            )
        if path == "/user/installations/100/repositories":
            return httpx.Response(
                200,
                json={
                    "repositories": [
                        {
                            "id": 10,
                            "name": "demo-ts",
                            "full_name": "alice/demo-ts",
                            "owner": {"login": "alice"},
                            "private": True,
                            "default_branch": "main",
                            "language": "TypeScript",
                            "html_url": "https://github.com/alice/demo-ts",
                        }
                    ]
                },
            )
        if path == "/app/installations/100/access_tokens":
            return httpx.Response(
                201,
                json={"token": "ghs_secret_inst_token", "expires_at": "2099-01-01T00:00:00Z"},
            )
        if path == "/repos/alice/demo-ts":
            return httpx.Response(
                200,
                json={
                    "id": 10,
                    "name": "demo-ts",
                    "full_name": "alice/demo-ts",
                    "owner": {"login": "alice"},
                    "private": True,
                    "default_branch": "main",
                    "language": "TypeScript",
                    "html_url": "https://github.com/alice/demo-ts",
                },
            )
        if path == "/repos/alice/demo-ts/branches":
            return httpx.Response(
                200,
                json=[{"name": "main", "commit": {"sha": "abc123"}, "protected": True}],
            )
        return httpx.Response(404, json={"message": "Not Found"})

    services = ServiceContainer.create(
        settings=test_settings,
        api_transport=httpx.MockTransport(api_handler),
    )
    session = services.session_manager.create_session(
        user=GitHubUserInfo(id=1, login="alice"),
        access_token="ghu_secret_user_token",
    )
    app = create_app(settings=test_settings, services=services)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            # Unauthenticated request fails
            unauth = await client.get("/github/repositories")
            assert unauth.status_code == 401

            headers = {"Authorization": f"Bearer {session.session_id}"}

            inst_resp = await client.get("/github/installations", headers=headers)
            assert inst_resp.status_code == 200
            assert inst_resp.json()["count"] == 1

            repos_resp = await client.get("/github/repositories", headers=headers)
            assert repos_resp.status_code == 200
            assert repos_resp.json()["repositories"][0]["full_name"] == "alice/demo-ts"

            repo_resp = await client.get(
                "/github/repositories/alice/demo-ts",
                params={"installation_id": 100},
                headers=headers,
            )
            assert repo_resp.status_code == 200
            assert repo_resp.json()["private"] is True
            assert "ghs_secret_inst_token" not in repo_resp.text
            assert "ghu_secret_user_token" not in repo_resp.text

            branches_resp = await client.get(
                "/github/repositories/alice/demo-ts/branches",
                params={"installation_id": 100},
                headers=headers,
            )
            assert branches_resp.status_code == 200
            assert branches_resp.json()["branches"][0]["name"] == "main"

            # Unauthorized installation rejected
            forbidden = await client.get(
                "/github/repositories/alice/demo-ts",
                params={"installation_id": 999},
                headers=headers,
            )
            assert forbidden.status_code == 403
    finally:
        await services.close()
