"""Unit tests for RepositoryService pagination, private repo access, and branches."""

from __future__ import annotations

import httpx
import pytest

from cloud.config import Settings
from cloud.github.exceptions import GitHubPermissionError
from cloud.github.github_api import GitHubAPIClient
from cloud.github.github_auth import GitHubAppAuth
from cloud.github.installation import InstallationService
from cloud.github.repositories import RepositoryService
from cloud.github.token_manager import InstallationTokenManager


@pytest.mark.asyncio
async def test_list_repositories_paginated_and_get_branches(test_settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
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
                            "suspended_at": None,
                        }
                    ]
                },
            )
        if path == "/user/installations/100/repositories":
            page = request.url.params.get("page", "1")
            if page == "1":
                return httpx.Response(
                    200,
                    json={
                        "repositories": [
                            {
                                "id": 11,
                                "name": "repo-one",
                                "full_name": "alice/repo-one",
                                "owner": {"login": "alice"},
                                "private": True,
                                "default_branch": "main",
                                "description": "Private TS repo",
                                "language": "TypeScript",
                                "html_url": "https://github.com/alice/repo-one",
                            }
                        ]
                    },
                    headers={
                        "Link": '<https://api.github.com/user/installations/100/repositories?page=2>; rel="next"'
                    },
                )
            return httpx.Response(
                200,
                json={
                    "repositories": [
                        {
                            "id": 12,
                            "name": "repo-two",
                            "full_name": "alice/repo-two",
                            "owner": {"login": "alice"},
                            "private": False,
                            "default_branch": "master",
                            "html_url": "https://github.com/alice/repo-two",
                        }
                    ]
                },
            )
        if path == "/app/installations/100/access_tokens":
            return httpx.Response(
                201,
                json={"token": "ghs_inst", "expires_at": "2099-01-01T00:00:00Z"},
            )
        if path == "/repos/alice/repo-one":
            return httpx.Response(
                200,
                json={
                    "id": 11,
                    "name": "repo-one",
                    "full_name": "alice/repo-one",
                    "owner": {"login": "alice"},
                    "private": True,
                    "default_branch": "main",
                    "language": "TypeScript",
                    "html_url": "https://github.com/alice/repo-one",
                },
            )
        if path == "/repos/alice/repo-one/branches":
            return httpx.Response(
                200,
                json=[
                    {"name": "main", "commit": {"sha": "aaa111"}, "protected": True},
                    {"name": "feat/auth", "commit": {"sha": "bbb222"}, "protected": False},
                ],
            )
        return httpx.Response(404, json={"message": "Not Found"})

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler)
    ) as client:
        inst_svc = InstallationService(api_client=client)
        tok_mgr = InstallationTokenManager(
            app_auth=GitHubAppAuth(settings=test_settings),
            api_client=client,
        )
        repo_svc = RepositoryService(
            api_client=client,
            installation_service=inst_svc,
            token_manager=tok_mgr,
        )

        repos, warnings = await repo_svc.list_repositories(user_token="ghu_alice")
        assert warnings == []
        assert [r.full_name for r in repos] == ["alice/repo-one", "alice/repo-two"]
        assert repos[0].private is True
        assert repos[0].default_branch == "main"

        default_branch = await repo_svc.get_default_branch(
            "alice", "repo-one", user_token="ghu_alice", installation_id=100
        )
        assert default_branch == "main"

        branches, _ = await repo_svc.list_branches(
            "alice", "repo-one", user_token="ghu_alice", installation_id=100
        )
        assert [b.name for b in branches] == ["main", "feat/auth"]

        with pytest.raises(GitHubPermissionError):
            await repo_svc.get_repository(
                "other", "forbidden", user_token="ghu_alice", installation_id=100
            )
