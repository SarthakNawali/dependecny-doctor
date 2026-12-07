"""Integration tests for GitHub pull request FastAPI routes."""

from __future__ import annotations

import httpx
import pytest

from cloud.config import Settings
from cloud.dependencies import ServiceContainer
from cloud.github.models import GitHubUserInfo
from cloud.main import create_app


@pytest.mark.asyncio
async def test_pull_request_routes(test_settings: Settings) -> None:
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
                            "repository_selection": "all",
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
                            "private": False,
                            "default_branch": "main",
                            "html_url": "https://github.com/alice/demo-ts",
                        }
                    ]
                },
            )
        if path == "/app/installations/100/access_tokens":
            return httpx.Response(
                201,
                json={"token": "ghs_inst", "expires_at": "2099-01-01T00:00:00Z"},
            )
        if path == "/repos/alice/demo-ts/pulls":
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 5,
                        "title": "Fix export signature",
                        "state": "open",
                        "base": {"ref": "main", "sha": "b1", "repo": {"full_name": "alice/demo-ts"}},
                        "head": {"ref": "fix", "sha": "h1", "repo": {"full_name": "alice/demo-ts"}},
                    }
                ],
            )
        if path == "/repos/alice/demo-ts/pulls/5":
            return httpx.Response(
                200,
                json={
                    "number": 5,
                    "title": "Fix export signature",
                    "state": "open",
                    "changed_files": 1,
                    "commits": 1,
                    "base": {"ref": "main", "sha": "b1", "repo": {"full_name": "alice/demo-ts"}},
                    "head": {"ref": "fix", "sha": "h1", "repo": {"full_name": "alice/demo-ts"}},
                },
            )
        if path == "/repos/alice/demo-ts/compare/b1...h1":
            return httpx.Response(200, json={"merge_base_commit": {"sha": "mb1"}})
        if path == "/repos/alice/demo-ts/pulls/5/files":
            return httpx.Response(
                200,
                json=[{"filename": "src/auth.ts", "status": "modified", "additions": 2, "deletions": 1, "changes": 3, "patch": "@@"}],
            )
        if path == "/repos/alice/demo-ts/pulls/5/commits":
            return httpx.Response(
                200,
                json=[{"sha": "h1", "commit": {"message": "fix signature", "author": {"name": "Alice"}}}],
            )
        if path == "/repos/alice/demo-ts/pulls/999":
            return httpx.Response(404, json={"message": "Not Found"})
        return httpx.Response(404, json={"message": "Not Found"})

    services = ServiceContainer.create(
        settings=test_settings,
        api_transport=httpx.MockTransport(api_handler),
    )
    session = services.session_manager.create_session(
        user=GitHubUserInfo(id=1, login="alice"),
        access_token="ghu_alice",
    )
    app = create_app(settings=test_settings, services=services)
    headers = {"Authorization": f"Bearer {session.session_id}"}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            pulls = await client.get(
                "/github/repositories/alice/demo-ts/pulls",
                params={"installation_id": 100, "state": "open"},
                headers=headers,
            )
            assert pulls.status_code == 200
            assert pulls.json()["count"] == 1

            pr = await client.get(
                "/github/repositories/alice/demo-ts/pulls/5",
                params={"installation_id": 100},
                headers=headers,
            )
            assert pr.status_code == 200
            assert pr.json()["merge_base_sha"] == "mb1"

            files = await client.get(
                "/github/repositories/alice/demo-ts/pulls/5/files",
                params={"installation_id": 100},
                headers=headers,
            )
            assert files.status_code == 200
            assert files.json()["files"][0]["path"] == "src/auth.ts"

            commits = await client.get(
                "/github/repositories/alice/demo-ts/pulls/5/commits",
                params={"installation_id": 100},
                headers=headers,
            )
            assert commits.status_code == 200
            assert commits.json()["commits"][0]["sha"] == "h1"

            missing_pr = await client.get(
                "/github/repositories/alice/demo-ts/pulls/999",
                params={"installation_id": 100},
                headers=headers,
            )
            assert missing_pr.status_code == 404
    finally:
        await services.close()
