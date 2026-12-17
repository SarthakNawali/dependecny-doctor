"""Integration tests for GitHub pull request FastAPI routes and authorization."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from cloud.config import Settings
from cloud.dependencies import ServiceContainer
from cloud.github.models import GitHubUserInfo
from cloud.main import create_app


@pytest.mark.asyncio
async def test_pull_request_routes_full_flow_and_schema_validation(
    test_settings: Settings,
) -> None:
    token_calls = 0

    def api_handler(request: httpx.Request) -> httpx.Response:
        nonlocal token_calls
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
                            "html_url": "https://github.com/alice/demo-ts",
                        }
                    ]
                },
            )
        if path == "/app/installations/100/access_tokens":
            token_calls += 1
            # First token expires immediately (inside refresh buffer) to verify automatic refresh
            delta = timedelta(seconds=10) if token_calls == 1 else timedelta(hours=1)
            expires = (datetime.now(timezone.utc) + delta).isoformat().replace("+00:00", "Z")
            return httpx.Response(
                201,
                json={"token": f"ghs_inst_{token_calls}", "expires_at": expires},
            )
        if path == "/repos/alice/demo-ts/pulls":
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 5,
                        "title": "Fix export signature",
                        "state": "open",
                        "user": {"login": "alice"},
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
                    "body": "Refactors auth export",
                    "state": "open",
                    "draft": False,
                    "changed_files": 1,
                    "commits": 1,
                    "additions": 2,
                    "deletions": 1,
                    "user": {"login": "alice"},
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
    alice_session = services.session_manager.create_session(
        user=GitHubUserInfo(id=1, login="alice"),
        access_token="ghu_alice_secret",
    )
    mallory_session = services.session_manager.create_session(
        user=GitHubUserInfo(id=2, login="mallory"),
        access_token="ghu_mallory_secret",
    )
    app = create_app(settings=test_settings, services=services)
    headers = {"Authorization": f"Bearer {alice_session.session_id}"}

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
            pr_data = pr.json()
            assert pr_data["merge_base_sha"] == "mb1"
            assert pr_data["merge_base_resolved"] is True
            assert "ghs_inst_" not in pr.text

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

            diff_resp = await client.get(
                "/github/repositories/alice/demo-ts/pulls/5/diff",
                params={"installation_id": 100},
                headers=headers,
            )
            assert diff_resp.status_code == 200
            diff_data = diff_resp.json()
            assert diff_data["base_ref"] == "mb1"
            assert diff_data["target_base_ref"] == "b1"
            assert diff_data["head_ref"] == "h1"
            assert diff_data["references_stable"] is True

            validate_resp = await client.get(
                "/github/repositories/alice/demo-ts/pulls/5/validate",
                params={"installation_id": 100},
                headers=headers,
            )
            assert validate_resp.status_code == 200
            val_data = validate_resp.json()
            assert val_data["valid"] is True
            assert val_data["changed_files_complete"] is True
            assert val_data["commits_complete"] is True
            assert val_data["merge_base_resolved"] is True

            analysis_resp = await client.get(
                "/github/repositories/alice/demo-ts/pulls/5/analysis-input",
                params={"installation_id": 100},
                headers=headers,
            )
            assert analysis_resp.status_code == 200
            analysis_data = analysis_resp.json()
            assert analysis_data["source"] == "github"
            assert analysis_data["pull_request"]["base_branch"] == "main"
            assert analysis_data["summary"]["changed_files"] == 1

            # Expired installation token refreshed automatically across requests
            assert token_calls >= 2

            # Missing PR returns 404
            missing_pr = await client.get(
                "/github/repositories/alice/demo-ts/pulls/999",
                params={"installation_id": 100},
                headers=headers,
            )
            assert missing_pr.status_code == 404

            # Unauthorized installation access rejected
            bad_install = await client.get(
                "/github/repositories/alice/demo-ts/pulls",
                params={"installation_id": 999},
                headers=headers,
            )
            assert bad_install.status_code == 403

            # Unauthorized repository access rejected
            bad_repo = await client.get(
                "/github/repositories/alice/secret-other/pulls",
                params={"installation_id": 100},
                headers=headers,
            )
            assert bad_repo.status_code == 403

            # Cross-user access rejected when Mallory lacks access to alice's repo
            mallory_headers = {"Authorization": f"Bearer {mallory_session.session_id}"}
            cross_user = await client.get(
                "/github/repositories/alice/demo-ts/pulls/5/validate",
                headers=mallory_headers,
            )
            assert cross_user.status_code == 404
    finally:
        await services.close()


@pytest.mark.asyncio
async def test_pull_request_routes_consistency_conflict_returns_409(
    test_settings: Settings,
) -> None:
    pr_reads = 0

    def api_handler(request: httpx.Request) -> httpx.Response:
        nonlocal pr_reads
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
        if path == "/repos/alice/demo-ts/pulls/5":
            pr_reads += 1
            return httpx.Response(
                200,
                json={
                    "number": 5,
                    "title": "Changing PR",
                    "state": "open",
                    "changed_files": 1,
                    "commits": 1,
                    "base": {"ref": "main", "sha": "b1", "repo": {"full_name": "alice/demo-ts"}},
                    "head": {"ref": "fix", "sha": f"h_{pr_reads}", "repo": {"full_name": "alice/demo-ts"}},
                },
            )
        if path.startswith("/repos/alice/demo-ts/compare/"):
            return httpx.Response(200, json={"merge_base_commit": {"sha": "mb1"}})
        if path == "/repos/alice/demo-ts/pulls/5/files":
            return httpx.Response(
                200,
                json=[{"filename": "src/auth.ts", "status": "modified", "patch": "@@"}],
            )
        if path == "/repos/alice/demo-ts/pulls/5/commits":
            return httpx.Response(200, json=[{"sha": "c1", "commit": {"message": "msg"}}])
        return httpx.Response(404)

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
            resp = await client.get(
                "/github/repositories/alice/demo-ts/pulls/5/diff",
                params={"installation_id": 100},
                headers=headers,
            )
            assert resp.status_code == 409
            assert resp.json()["error"] == "pull_request_consistency_error"
    finally:
        await services.close()
