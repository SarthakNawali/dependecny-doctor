"""Integration tests for POST /github/snapshot endpoint."""

from __future__ import annotations

import httpx
import pytest

from backend.main import create_app as create_analysis_app
from cloud.config import Settings
from cloud.dependencies import ServiceContainer
from cloud.github.models import GitHubUserInfo
from cloud.main import create_app
from tests.conftest import encode_b64


@pytest.mark.asyncio
async def test_snapshot_endpoint_end_to_end_and_error_cases(test_settings: Settings) -> None:
    rate_limit_repo = False

    def api_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/user/installations":
            return httpx.Response(
                200,
                json={
                    "installations": [
                        {
                            "id": 123456,
                            "target_type": "User",
                            "repository_selection": "selected",
                            "account": {"id": 1, "login": "username", "type": "User"},
                        }
                    ]
                },
            )
        if path == "/user/installations/123456/repositories":
            return httpx.Response(
                200,
                json={
                    "repositories": [
                        {
                            "id": 10,
                            "name": "dependency-doctor-demo",
                            "full_name": "username/dependency-doctor-demo",
                            "owner": {"login": "username"},
                            "private": True,
                            "default_branch": "main",
                            "size": 100,
                            "html_url": "https://github.com/username/dependency-doctor-demo",
                        }
                    ]
                },
            )
        if path == "/app/installations/123456/access_tokens":
            return httpx.Response(
                201,
                json={"token": "ghs_secret_inst_token", "expires_at": "2099-01-01T00:00:00Z"},
            )
        if rate_limit_repo:
            return httpx.Response(
                429,
                json={"message": "Rate limit exceeded"},
                headers={"Retry-After": "120"},
            )
        if path == "/repos/username/dependency-doctor-demo/pulls/5":
            return httpx.Response(
                200,
                json={
                    "number": 5,
                    "title": "Breaking change in auth.ts",
                    "state": "open",
                    "changed_files": 1,
                    "base": {"ref": "main", "sha": "target_sha", "repo": {"full_name": "username/dependency-doctor-demo"}},
                    "head": {"ref": "feat/auth", "sha": "head_sha", "repo": {"full_name": "username/dependency-doctor-demo"}},
                },
            )
        if path == "/repos/username/dependency-doctor-demo/compare/target_sha...head_sha":
            return httpx.Response(200, json={"merge_base_commit": {"sha": "base_sha"}})
        if path == "/repos/username/dependency-doctor-demo/pulls/5/files":
            return httpx.Response(
                200,
                json=[{"filename": "src/auth.ts", "status": "modified", "additions": 2, "deletions": 1, "patch": "@@"}],
            )
        if path == "/repos/username/dependency-doctor-demo/git/trees/base_sha":
            return httpx.Response(
                200,
                json={
                    "sha": "base_sha",
                    "truncated": False,
                    "tree": [
                        {"path": "src/auth.ts", "mode": "100644", "type": "blob", "sha": "b_auth_1", "size": 30},
                        {"path": "src/checkout.ts", "mode": "100644", "type": "blob", "sha": "b_chk", "size": 45},
                    ],
                },
            )
        if path == "/repos/username/dependency-doctor-demo/git/trees/head_sha":
            return httpx.Response(
                200,
                json={
                    "sha": "head_sha",
                    "truncated": False,
                    "tree": [
                        {"path": "src/auth.ts", "mode": "100644", "type": "blob", "sha": "b_auth_2", "size": 40},
                        {"path": "src/checkout.ts", "mode": "100644", "type": "blob", "sha": "b_chk", "size": 45},
                    ],
                },
            )
        if path == "/repos/username/dependency-doctor-demo/git/blobs/b_auth_1":
            return httpx.Response(200, json={"encoding": "base64", "content": encode_b64("export const v = 1;")})
        if path == "/repos/username/dependency-doctor-demo/git/blobs/b_auth_2":
            return httpx.Response(200, json={"encoding": "base64", "content": encode_b64("export const v = 'two';")})
        if path == "/repos/username/dependency-doctor-demo/git/blobs/b_chk":
            return httpx.Response(200, json={"encoding": "base64", "content": encode_b64("import { v } from './auth';")})
        return httpx.Response(404, json={"message": "Not Found"})

    services = ServiceContainer.create(
        settings=test_settings,
        api_transport=httpx.MockTransport(api_handler),
    )
    session = services.session_manager.create_session(
        user=GitHubUserInfo(id=1, login="username"),
        access_token="ghu_secret_user_token",
    )
    app = create_app(settings=test_settings, services=services)
    headers = {"Authorization": f"Bearer {session.session_id}"}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            resp = await client.post(
                "/github/snapshot",
                json={
                    "installation_id": 123456,
                    "owner": "username",
                    "repository": "dependency-doctor-demo",
                    "pull_request_number": 5,
                },
                headers=headers,
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["source"] == "github"
            assert data["repository"] == "username/dependency-doctor-demo"
            assert data["base_ref"] == "base_sha"
            assert data["head_ref"] == "head_sha"
            assert data["target_base_ref"] == "target_sha"
            assert data["base_files"]["src/auth.ts"] == "export const v = 1;"
            assert data["head_files"]["src/auth.ts"] == "export const v = 'two';"
            assert data["head_files"]["src/checkout.ts"] == "import { v } from './auth';"
            assert data["metadata"]["snapshot_complete"] is True
            assert "ghs_secret_inst_token" not in resp.text
            assert "ghu_secret_user_token" not in resp.text

            # Send the exact cloud response through the local analyzer.
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=create_analysis_app()),
                base_url="http://localhost",
            ) as analyzer:
                result = await analyzer.post("/analyze/github", json=data)
            assert result.status_code == 200
            assert result.json()["analysis"]["direct_files"] == ["src/checkout.ts"]
            assert result.json()["graph"]["edges"][0]["target"] == "src/auth.ts"

            # Unauthorized private repository rejected
            unauth_repo = await client.post(
                "/github/snapshot",
                json={
                    "installation_id": 123456,
                    "owner": "username",
                    "repository": "other-private-repo",
                    "pull_request_number": 1,
                },
                headers=headers,
            )
            assert unauth_repo.status_code == 403

            # Path traversal in owner/repository rejected by Pydantic validation
            traversal = await client.post(
                "/github/snapshot",
                json={
                    "installation_id": 123456,
                    "owner": "../etc",
                    "repository": "passwd",
                    "pull_request_number": 1,
                },
                headers=headers,
            )
            assert traversal.status_code == 422

            # GitHub rate limit returns 429 with Retry-After header
            rate_limit_repo = True
            rl_resp = await client.post(
                "/github/snapshot",
                json={
                    "installation_id": 123456,
                    "owner": "username",
                    "repository": "dependency-doctor-demo",
                    "pull_request_number": 5,
                },
                headers=headers,
            )
            assert rl_resp.status_code == 429
            assert rl_resp.headers["Retry-After"] == "120"
    finally:
        await services.close()


@pytest.mark.asyncio
async def test_snapshot_route_auth_isolation_validation_and_headers(
    test_settings: Settings,
) -> None:
    def api_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/user/installations":
            if request.headers.get("Authorization") == "Bearer ghu_mallory":
                return httpx.Response(200, json={"installations": []})
            return httpx.Response(
                200,
                json={
                    "installations": [
                        {
                            "id": 123456,
                            "target_type": "User",
                            "repository_selection": "selected",
                            "account": {"id": 1, "login": "username", "type": "User"},
                        }
                    ]
                },
            )
        if path == "/user/installations/123456/repositories":
            return httpx.Response(
                200,
                json={
                    "repositories": [
                        {
                            "id": 10,
                            "name": "dependency-doctor-demo",
                            "full_name": "username/dependency-doctor-demo",
                            "owner": {"login": "username"},
                            "private": True,
                            "default_branch": "main",
                            "size": 50,
                            "html_url": "https://github.com/username/dependency-doctor-demo",
                        }
                    ]
                },
            )
        if path == "/app/installations/123456/access_tokens":
            return httpx.Response(
                201,
                json={"token": "ghs_inst", "expires_at": "2099-01-01T00:00:00Z"},
            )
        return httpx.Response(404, json={"message": "Not Found"})

    services = ServiceContainer.create(
        settings=test_settings,
        api_transport=httpx.MockTransport(api_handler),
    )
    alice = services.session_manager.create_session(
        user=GitHubUserInfo(id=1, login="username"),
        access_token="ghu_alice",
    )
    mallory = services.session_manager.create_session(
        user=GitHubUserInfo(id=2, login="mallory"),
        access_token="ghu_mallory",
    )
    app = create_app(settings=test_settings, services=services)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            # Missing session -> 401
            unauth = await client.post(
                "/github/snapshot",
                json={"owner": "username", "repository": "dependency-doctor-demo", "pull_request_number": 5},
            )
            assert unauth.status_code == 401

            # Cross-user isolation -> 403
            cross_user = await client.post(
                "/github/snapshot",
                json={"owner": "username", "repository": "dependency-doctor-demo", "pull_request_number": 5},
                headers={"Authorization": f"Bearer {mallory.session_id}"},
            )
            assert cross_user.status_code == 403

            # Extra unexpected field -> 422
            extra = await client.post(
                "/github/snapshot",
                json={
                    "owner": "username",
                    "repository": "dependency-doctor-demo",
                    "pull_request_number": 5,
                    "unexpected": "value",
                },
                headers={"Authorization": f"Bearer {alice.session_id}"},
            )
            assert extra.status_code == 422

            # Non-existent PR -> 404
            missing_pr = await client.post(
                "/github/snapshot",
                json={"owner": "username", "repository": "dependency-doctor-demo", "pull_request_number": 999},
                headers={"Authorization": f"Bearer {alice.session_id}"},
            )
            assert missing_pr.status_code == 404
    finally:
        await services.close()
