"""Unit tests for InstallationService access verification and suspension handling."""

from __future__ import annotations

import httpx
import pytest

from cloud.config import Settings
from cloud.github.exceptions import GitHubInstallationError, GitHubPermissionError
from cloud.github.github_api import GitHubAPIClient
from cloud.github.installation import InstallationService


def _make_installations_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/user/installations":
            return httpx.Response(
                200,
                json={
                    "total_count": 2,
                    "installations": [
                        {
                            "id": 100,
                            "app_id": 999001,
                            "target_type": "User",
                            "repository_selection": "selected",
                            "account": {"id": 1, "login": "alice", "type": "User"},
                            "permissions": {"contents": "read"},
                            "suspended_at": None,
                        },
                        {
                            "id": 200,
                            "app_id": 999001,
                            "target_type": "Organization",
                            "repository_selection": "all",
                            "account": {"id": 2, "login": "suspended-org", "type": "Organization"},
                            "permissions": {"contents": "read"},
                            "suspended_at": "2026-12-01T00:00:00Z",
                        },
                    ],
                },
            )
        if request.url.path == "/user/installations/100/repositories":
            return httpx.Response(
                200,
                json={
                    "total_count": 1,
                    "repositories": [
                        {
                            "id": 501,
                            "name": "private-app",
                            "full_name": "alice/private-app",
                            "owner": {"login": "alice"},
                            "private": True,
                            "default_branch": "main",
                            "html_url": "https://github.com/alice/private-app",
                        }
                    ],
                },
            )
        return httpx.Response(404, json={"message": "Not Found"})

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_verify_installation_and_repository_access(test_settings: Settings) -> None:
    async with GitHubAPIClient(
        settings=test_settings, transport=_make_installations_transport()
    ) as client:
        service = InstallationService(api_client=client)

        installations, _ = await service.list_user_installations("ghu_alice")
        assert len(installations) == 2
        assert installations[0].is_suspended is False
        assert installations[1].is_suspended is True

        repo = await service.verify_repository_access(
            100, "alice", "private-app", user_token="ghu_alice"
        )
        assert repo.full_name == "alice/private-app"
        assert repo.private is True

        # Reject unauthorized installation ID (IDOR)
        with pytest.raises(GitHubPermissionError, match="does not have access"):
            await service.verify_user_installation_access(999, user_token="ghu_alice")

        # Reject suspended installation
        with pytest.raises(GitHubInstallationError, match="suspended"):
            await service.verify_user_installation_access(200, user_token="ghu_alice")

        # Reject repository not in installation/user scope
        with pytest.raises(GitHubPermissionError, match="not authorized"):
            await service.verify_repository_access(
                100, "alice", "secret-other-repo", user_token="ghu_alice"
            )
