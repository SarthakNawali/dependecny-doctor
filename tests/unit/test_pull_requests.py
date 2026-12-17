"""Comprehensive unit tests for PullRequestService retrieval, normalization, and validation."""

from __future__ import annotations

import httpx
import pytest

from cloud.config import Settings
from cloud.github.exceptions import (
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubServerError,
    GitHubTimeoutError,
    GitHubValidationError,
    PullRequestConsistencyError,
)
from cloud.github.github_api import GitHubAPIClient
from cloud.github.pull_requests import PullRequestService


@pytest.mark.asyncio
async def test_list_pull_requests_empty_state_filtering_and_pagination(
    test_settings: Settings,
) -> None:
    observed_states: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/octo/empty-repo/pulls":
            return httpx.Response(200, json=[])
        if request.url.path == "/repos/octo/demo/pulls":
            state = request.url.params.get("state", "open")
            observed_states.append(state)
            page = request.url.params.get("page", "1")
            if page == "1":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "number": 10,
                            "title": "PR 10",
                            "state": "open",
                            "user": {"login": "alice"},
                            "base": {"ref": "main", "sha": "b10", "repo": {"full_name": "octo/demo"}},
                            "head": {"ref": "feat/10", "sha": "h10", "repo": {"full_name": "octo/demo"}},
                        }
                    ],
                    headers={
                        "Link": '<https://api.github.com/repos/octo/demo/pulls?state=all&page=2>; rel="next"'
                    },
                )
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 9,
                        "title": "PR 9",
                        "state": "closed",
                        "merged_at": "2026-12-01T00:00:00Z",
                        "user": {"login": "bob"},
                        "base": {"ref": "main", "sha": "b9", "repo": {"full_name": "octo/demo"}},
                        "head": {"ref": "feat/9", "sha": "h9", "repo": {"full_name": "fork/demo"}},
                    }
                ],
            )
        return httpx.Response(404)

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler)
    ) as client:
        service = PullRequestService(api_client=client)

        empty_pulls, warnings = await service.list_pull_requests("octo", "empty-repo", token="ghs_tok")
        assert empty_pulls == []
        assert warnings == []

        pulls, _ = await service.list_pull_requests(
            "octo", "demo", token="ghs_tok", state="all", sort="created", direction="asc"
        )
        assert [p.number for p in pulls] == [10, 9]
        assert pulls[0].is_fork is False
        assert pulls[1].is_fork is True
        assert pulls[1].merged is True
        assert observed_states[0] == "all"

        with pytest.raises(ValueError, match="state"):
            await service.list_pull_requests("octo", "demo", token="ghs_tok", state="invalid")


@pytest.mark.asyncio
async def test_pull_request_files_statuses_pagination_duplicates_and_missing_patches(
    test_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/octo/demo/pulls/5":
            return httpx.Response(
                200,
                json={
                    "number": 5,
                    "title": "Refactor auth module",
                    "body": "Updates token validation",
                    "state": "open",
                    "merged": False,
                    "draft": True,
                    "commits": 2,
                    "changed_files": 5,
                    "additions": 10,
                    "deletions": 4,
                    "user": {"id": 1, "login": "octocat"},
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
            page = request.url.params.get("page", "1")
            if page == "1":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "filename": "src/added.ts",
                            "status": "added",
                            "additions": 5,
                            "deletions": 0,
                            "changes": 5,
                            "patch": "@@ -0,0 +1,5 @@",
                            "sha": "sha_add",
                        },
                        {
                            "filename": "src/auth.ts",
                            "status": "modified",
                            "additions": 3,
                            "deletions": 2,
                            "changes": 5,
                            "patch": "@@ -1,3 +1,4 @@",
                            "sha": "sha_mod",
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
                    ],
                    headers={
                        "Link": '<https://api.github.com/repos/octo/demo/pulls/5/files?page=2>; rel="next"'
                    },
                )
            return httpx.Response(
                200,
                json=[
                    {
                        "filename": "src/legacy.ts",
                        "status": "removed",
                        "additions": 0,
                        "deletions": 1,
                        "changes": 1,
                        "patch": None,
                    },
                    {
                        "filename": "src/copied.ts",
                        "status": "copied",
                        "additions": 1,
                        "deletions": 0,
                        "changes": 1,
                        "patch": "@@",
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

        pr = await service.get_pull_request("octo", "demo", 5, token="ghs_tok")
        assert pr.merge_base_sha == "merge_base_sha_123"
        assert pr.merge_base_resolved is True
        assert pr.draft is True
        assert pr.body == "Updates token validation"
        assert pr.is_fork is True

        files_res = await service.get_changed_files(
            "octo", "demo", 5, token="ghs_tok", expected_changed_files=5
        )
        assert files_res.truncated is False
        assert [f.status for f in files_res.files] == [
            "added",
            "modified",
            "renamed",
            "deleted",
            "copied",
        ]
        assert files_res.files[2].previous_path == "src/oldName.ts"
        assert files_res.files[2].patch_available is False

        commits_res = await service.get_pull_request_commits(
            "octo", "demo", 5, token="ghs_tok", expected_commits=2
        )
        assert len(commits_res.commits) == 2
        assert commits_res.truncated is False

        analysis_input = await service.get_pull_request_analysis_input(
            "octo", "demo", 5, token="ghs_tok"
        )
        assert analysis_input.source == "github"
        assert analysis_input.base_ref == "merge_base_sha_123"
        assert analysis_input.target_base_ref == "base_target_sha"
        assert analysis_input.head_ref == "head_sha"
        assert analysis_input.summary.changed_files == 5
        assert analysis_input.summary.commits == 2
        assert analysis_input.metadata.merge_base_resolved is True
        assert analysis_input.metadata.references_stable is True

        with pytest.raises(ValueError, match="positive integer"):
            await service.get_pull_request("octo", "demo", 0, token="ghs_tok")

        with pytest.raises(GitHubNotFoundError):
            await service.get_pull_request("octo", "demo", 9999, token="ghs_tok")


@pytest.mark.asyncio
async def test_merge_base_unavailable_never_substitutes_target_base_sha(
    test_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/octo/demo/pulls/7":
            return httpx.Response(
                200,
                json={
                    "number": 7,
                    "title": "Fork PR with missing compare",
                    "state": "open",
                    "commits": 1,
                    "changed_files": 1,
                    "user": {"login": "forker"},
                    "base": {"ref": "main", "sha": "target_sha", "repo": {"full_name": "octo/demo"}},
                    "head": {"ref": "patch", "sha": "fork_head_sha", "repo": None},
                },
            )
        if path == "/repos/octo/demo/compare/target_sha...fork_head_sha":
            return httpx.Response(404, json={"message": "Not Found"})
        if path == "/repos/octo/demo/pulls/7/files":
            return httpx.Response(
                200,
                json=[{"filename": "src/app.ts", "status": "custom_status", "patch": "@@"}],
            )
        if path == "/repos/octo/demo/pulls/7/commits":
            return httpx.Response(
                200,
                json=[{"sha": "fork_head_sha", "commit": {"message": "fork commit"}}],
            )
        return httpx.Response(404)

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler)
    ) as client:
        service = PullRequestService(api_client=client)
        validation = await service.validate_pull_request("octo", "demo", 7, token="ghs_tok")
        assert validation.merge_base_resolved is False
        assert validation.base_ref is None
        assert validation.target_base_ref == "target_sha"
        assert validation.valid is True
        assert any("merge-base" in w.lower() for w in validation.warnings)

        analysis_input = await service.get_pull_request_analysis_input("octo", "demo", 7, token="ghs_tok")
        assert analysis_input.base_ref is None
        assert analysis_input.metadata.merge_base_resolved is False
        assert analysis_input.changed_files[0].status == "custom_status"


@pytest.mark.asyncio
async def test_incomplete_files_duplicate_paths_and_commit_limit_detection(
    test_settings: Settings,
) -> None:
    commits_250 = [
        {"sha": f"sha_{i}", "commit": {"message": f"commit {i}"}}
        for i in range(250)
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/octo/demo/pulls/8":
            return httpx.Response(
                200,
                json={
                    "number": 8,
                    "title": "Large PR",
                    "state": "open",
                    "commits": 260,
                    "changed_files": 4,
                    "base": {"ref": "main", "sha": "b8", "repo": {"full_name": "octo/demo"}},
                    "head": {"ref": "feat", "sha": "h8", "repo": {"full_name": "octo/demo"}},
                },
            )
        if path == "/repos/octo/demo/compare/b8...h8":
            return httpx.Response(200, json={"merge_base_commit": {"sha": "mb8"}})
        if path == "/repos/octo/demo/pulls/8/files":
            return httpx.Response(
                200,
                json=[
                    {"filename": "src/a.ts", "status": "modified", "patch": "@@"},
                    {"filename": "src/a.ts", "status": "modified", "patch": "@@"},
                ],
            )
        if path == "/repos/octo/demo/pulls/8/commits":
            return httpx.Response(200, json=commits_250)
        return httpx.Response(404)

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler)
    ) as client:
        service = PullRequestService(api_client=client)
        validation = await service.validate_pull_request("octo", "demo", 8, token="ghs_tok")
        assert validation.valid is False
        assert validation.changed_files_complete is False
        assert validation.commits_complete is False
        assert validation.duplicate_paths_detected is True
        assert len(validation.errors) >= 3


@pytest.mark.asyncio
async def test_consistency_retry_on_pr_update_and_conflict_when_still_unstable(
    test_settings: Settings,
) -> None:
    head_sequence = ["head_v1", "head_v2", "head_v2", "head_v2"]
    pr_reads = 0

    def handler_recovers(request: httpx.Request) -> httpx.Response:
        nonlocal pr_reads
        path = request.url.path
        if path == "/repos/octo/demo/pulls/3":
            sha = head_sequence[min(pr_reads, len(head_sequence) - 1)]
            pr_reads += 1
            return httpx.Response(
                200,
                json={
                    "number": 3,
                    "title": "Active PR",
                    "state": "open",
                    "commits": 1,
                    "changed_files": 1,
                    "base": {"ref": "main", "sha": "base_sha", "repo": {"full_name": "octo/demo"}},
                    "head": {"ref": "feat", "sha": sha, "repo": {"full_name": "octo/demo"}},
                },
            )
        if path.startswith("/repos/octo/demo/compare/"):
            return httpx.Response(200, json={"merge_base_commit": {"sha": "mb_sha"}})
        if path == "/repos/octo/demo/pulls/3/files":
            return httpx.Response(200, json=[{"filename": "src/a.ts", "status": "modified", "patch": "@@"}])
        if path == "/repos/octo/demo/pulls/3/commits":
            return httpx.Response(200, json=[{"sha": "head_v2", "commit": {"message": "v2"}}])
        return httpx.Response(404)

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler_recovers)
    ) as client:
        service = PullRequestService(api_client=client)
        diff_res = await service.get_pull_request_diff("octo", "demo", 3, token="ghs_tok")
        assert diff_res.head_ref == "head_v2"
        assert diff_res.references_stable is True

    # Now simulate continuous mutation on every read -> must raise PullRequestConsistencyError
    unstable_reads = 0

    def handler_always_changes(request: httpx.Request) -> httpx.Response:
        nonlocal unstable_reads
        path = request.url.path
        if path == "/repos/octo/demo/pulls/3":
            unstable_reads += 1
            return httpx.Response(
                200,
                json={
                    "number": 3,
                    "title": "Mutating PR",
                    "state": "open",
                    "commits": 1,
                    "changed_files": 1,
                    "base": {"ref": "main", "sha": "base_sha", "repo": {"full_name": "octo/demo"}},
                    "head": {"ref": "feat", "sha": f"head_v{unstable_reads}", "repo": {"full_name": "octo/demo"}},
                },
            )
        if path.startswith("/repos/octo/demo/compare/"):
            return httpx.Response(200, json={"merge_base_commit": {"sha": "mb_sha"}})
        if path == "/repos/octo/demo/pulls/3/files":
            return httpx.Response(200, json=[{"filename": "src/a.ts", "status": "modified", "patch": "@@"}])
        if path == "/repos/octo/demo/pulls/3/commits":
            return httpx.Response(200, json=[{"sha": "c1", "commit": {"message": "msg"}}])
        return httpx.Response(404)

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler_always_changes)
    ) as client:
        service = PullRequestService(api_client=client)
        with pytest.raises(PullRequestConsistencyError):
            await service.get_pull_request_analysis_input(
                "octo", "demo", 3, token="ghs_tok", max_consistency_retries=1
            )


@pytest.mark.asyncio
async def test_pr_service_rejects_mismatched_repo_and_propagates_rate_limit_timeout_5xx(
    test_settings: Settings,
) -> None:
    def handler_mismatch(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "number": 1,
                "title": "Wrong repo",
                "state": "open",
                "base": {"ref": "main", "sha": "b", "repo": {"full_name": "other/repo"}},
                "head": {"ref": "feat", "sha": "h", "repo": {"full_name": "other/repo"}},
            },
        )

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(handler_mismatch)
    ) as client:
        service = PullRequestService(api_client=client)
        with pytest.raises(GitHubValidationError, match="belongs to"):
            await service.get_pull_request("octo", "demo", 1, token="ghs_tok")

    def handler_rate_limit(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"message": "Rate limit"}, headers={"Retry-After": "60"})

    async with GitHubAPIClient(
        settings=test_settings,
        transport=httpx.MockTransport(handler_rate_limit),
        max_retries=0,
    ) as client:
        service = PullRequestService(api_client=client)
        with pytest.raises(GitHubRateLimitError):
            await service.list_pull_requests("octo", "demo", token="ghs_tok")

    def handler_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    async with GitHubAPIClient(
        settings=test_settings,
        transport=httpx.MockTransport(handler_timeout),
        max_retries=0,
    ) as client:
        service = PullRequestService(api_client=client)
        with pytest.raises(GitHubTimeoutError):
            await service.list_pull_requests("octo", "demo", token="ghs_tok")

    def handler_500(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, json={"message": "Bad Gateway"})

    async with GitHubAPIClient(
        settings=test_settings,
        transport=httpx.MockTransport(handler_500),
        max_retries=0,
    ) as client:
        service = PullRequestService(api_client=client)
        with pytest.raises(GitHubServerError):
            await service.list_pull_requests("octo", "demo", token="ghs_tok")
