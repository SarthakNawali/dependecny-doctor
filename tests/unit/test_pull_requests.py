"""Unit tests for PullRequestService including renames, missing patches, and fork PRs."""

from __future__ import annotations

import httpx
import pytest

from cloud.config import Settings
from cloud.github.exceptions import GitHubNotFoundError
from cloud.github.github_api import GitHubAPIClient
from cloud.github.pull_requests import PullRequestService


@pytest.mark.asyncio
async def test_pull_request_metadata_files_commits_and_merge_base(test_settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/octo/demo/pulls":
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 5,
                        "title": "Refactor auth module",
                        "state": "open",
                        "user": {"login": "octocat"},
                        "base": {"ref": "main", "sha": "base_target_sha", "repo": {"full_name": "octo/demo"}},
                        "head": {"ref": "feat/auth", "sha": "head_sha", "repo": {"full_name": "forker/demo"}},
                    }
                ],
            )
        if path == "/repos/octo/demo/pulls/5":
            return httpx.Response(
                200,
                json={
                    "number": 5,
                    "title": "Refactor auth module",
                    "state": "open",
                    "merged": False,
                    "draft": False,
                    "commits": 2,
                    "changed_files": 4,
                    "user": {"login": "octocat"},
                    "base": {"ref": "main", "sha": "base_target_sha", "repo": {"full_name": "octo/demo"}},
                    "head": {"ref": "feat/auth", "sha": "head_sha", "repo": {"full_name": "forker/demo"}},
                },
            )
        if path == "/repos/octo/demo/compare/base_target_sha...head_sha":
            return httpx.Response(
                200,
                json={"merge_base_commit": {"sha": "merge_base_sha_123"}},
            )
        if path == "/repos/octo/demo/pulls/5/files":
            return httpx.Response(
                200,
                json=[
                    {
                        "filename": "src/auth.ts",
                        "status": "modified",
                        "additions": 5,
                        "deletions": 2,
                        "changes": 7,
                        "patch": "@@ -1,3 +1,6 @@\n+export const x = 1;",
                    },
                    {
                        "filename": "src/newName.ts",
                        "previous_filename": "src/oldName.ts",
                        "status": "renamed",
                        "additions": 1,
                        "deletions": 1,
                        "changes": 2,
                        "patch": None,
                    },
                    {
                        "filename": "src/legacy.ts",
                        "status": "removed",
                        "additions": 0,
                        "deletions": 10,
                        "changes": 10,
                        "patch": None,
                    },
                ],
            )
        if path == "/repos/octo/demo/pulls/5/commits":
            return httpx.Response(
                200,
                json=[
                    {
                        "sha": "c1",
                        "commit": {"message": "first commit", "author": {"name": "Octo", "date": "2026-12-07T00:00:00Z"}},
                        "author": {"login": "octocat"},
                    },
                    {
                        "sha": "c2",
                        "commit": {"message": "second commit", "author": {"name": "Octo", "date": "2026-12-07T01:00:00Z"}},
                        "author": {"login": "octocat"},
                    },
                ],
            )
        return httpx.Response(404, json={"message": "Not Found"})

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler)
    ) as client:
        service = PullRequestService(api_client=client)

        pulls, _ = await service.list_pull_requests("octo", "demo", token="ghs_tok", state="all")
        assert len(pulls) == 1
        assert pulls[0].is_fork is True

        pr = await service.get_pull_request("octo", "demo", 5, token="ghs_tok")
        assert pr.merge_base_sha == "merge_base_sha_123"
        assert pr.base_sha == "base_target_sha"
        assert pr.head_sha == "head_sha"
        assert pr.is_fork is True

        files_res = await service.list_pull_request_files(
            "octo", "demo", 5, token="ghs_tok", expected_changed_files=4
        )
        assert files_res.truncated is True  # expected 4, got 3
        assert files_res.files[0].status == "modified"
        assert files_res.files[0].patch_available is True
        assert files_res.files[1].status == "renamed"
        assert files_res.files[1].previous_path == "src/oldName.ts"
        assert files_res.files[1].patch_available is False
        assert files_res.files[2].status == "deleted"

        commits_res = await service.list_pull_request_commits(
            "octo", "demo", 5, token="ghs_tok", expected_commits=2
        )
        assert len(commits_res.commits) == 2
        assert commits_res.truncated is False

        with pytest.raises(ValueError, match="positive integer"):
            await service.get_pull_request("octo", "demo", 0, token="ghs_tok")

        with pytest.raises(GitHubNotFoundError):
            await service.get_pull_request("octo", "demo", 9999, token="ghs_tok")
