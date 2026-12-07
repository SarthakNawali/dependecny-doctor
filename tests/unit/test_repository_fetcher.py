"""Unit tests for RepositoryFetcher snapshots, limits, exclusions, and truncation."""

from __future__ import annotations

import httpx
import pytest

from cloud.config import Settings
from cloud.github.github_api import GitHubAPIClient
from cloud.github.github_auth import GitHubAppAuth
from cloud.github.installation import InstallationService
from cloud.github.pull_requests import PullRequestService
from cloud.github.repositories import RepositoryService
from cloud.github.repository_fetcher import (
    RepositoryFetcher,
    RepositorySizeLimitError,
    is_relevant_source_file,
)
from cloud.github.token_manager import InstallationTokenManager
from tests.conftest import encode_b64


def test_file_filtering_includes_ts_js_config_and_excludes_secrets_and_deps() -> None:
    assert is_relevant_source_file("src/auth.ts") is True
    assert is_relevant_source_file("src/App.tsx") is True
    assert is_relevant_source_file("src/index.js") is True
    assert is_relevant_source_file("package.json") is True
    assert is_relevant_source_file("tsconfig.json") is True

    assert is_relevant_source_file("node_modules/pkg/index.js") is False
    assert is_relevant_source_file(".git/config") is False
    assert is_relevant_source_file("dist/bundle.js") is False
    assert is_relevant_source_file(".env") is False
    assert is_relevant_source_file(".env.local") is False
    assert is_relevant_source_file("certs/key.pem") is False
    assert is_relevant_source_file("package-lock.json") is False
    assert is_relevant_source_file("assets/logo.png") is False


def _build_fetcher(
    settings: Settings,
    transport: httpx.MockTransport,
) -> tuple[GitHubAPIClient, RepositoryFetcher]:
    client = GitHubAPIClient(settings=settings, transport=transport)
    inst_svc = InstallationService(api_client=client)
    tok_mgr = InstallationTokenManager(
        app_auth=GitHubAppAuth(settings=settings),
        api_client=client,
    )
    repo_svc = RepositoryService(
        api_client=client,
        installation_service=inst_svc,
        token_manager=tok_mgr,
    )
    pr_svc = PullRequestService(api_client=client)
    fetcher = RepositoryFetcher(
        api_client=client,
        installation_service=inst_svc,
        token_manager=tok_mgr,
        repository_service=repo_svc,
        pull_request_service=pr_svc,
        settings=settings,
    )
    return client, fetcher


@pytest.mark.asyncio
async def test_fetch_pr_snapshot_base_head_deleted_and_renamed(test_settings: Settings) -> None:
    blob_calls: list[str] = []

    blobs = {
        "blob_auth_v1": encode_b64("export function login() { return true; }"),
        "blob_auth_v2": encode_b64("export function login(user: string) { return Boolean(user); }"),
        "blob_checkout": encode_b64("import { login } from './auth';\nexport const ok = login();"),
        "blob_old": encode_b64("export const legacy = 1;"),
        "blob_new": encode_b64("export const legacy = 2;"),
        "blob_deleted": encode_b64("export const dead = true;"),
        "blob_pkg": encode_b64('{"name": "demo"}'),
        "blob_env": encode_b64("SECRET=should_never_be_fetched"),
    }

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
                            "account": {"id": 1, "login": "octo", "type": "User"},
                            "suspended_at": None,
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
                            "id": 1,
                            "name": "demo",
                            "full_name": "octo/demo",
                            "owner": {"login": "octo"},
                            "private": True,
                            "default_branch": "main",
                            "size": 120,
                            "html_url": "https://github.com/octo/demo",
                        }
                    ]
                },
            )
        if path == "/app/installations/100/access_tokens":
            return httpx.Response(
                201,
                json={"token": "ghs_inst", "expires_at": "2099-01-01T00:00:00Z"},
            )
        if path == "/repos/octo/demo/pulls/5":
            return httpx.Response(
                200,
                json={
                    "number": 5,
                    "title": "Update login",
                    "state": "open",
                    "changed_files": 3,
                    "base": {"ref": "main", "sha": "target_base_sha", "repo": {"full_name": "octo/demo"}},
                    "head": {"ref": "feat/login", "sha": "head_sha", "repo": {"full_name": "octo/demo"}},
                },
            )
        if path == "/repos/octo/demo/compare/target_base_sha...head_sha":
            return httpx.Response(200, json={"merge_base_commit": {"sha": "merge_base_sha"}})
        if path == "/repos/octo/demo/pulls/5/files":
            return httpx.Response(
                200,
                json=[
                    {"filename": "src/auth.ts", "status": "modified", "additions": 1, "deletions": 1, "patch": "@@"},
                    {"filename": "src/new.ts", "previous_filename": "src/old.ts", "status": "renamed", "additions": 1, "deletions": 1, "patch": "@@"},
                    {"filename": "src/dead.ts", "status": "removed", "additions": 0, "deletions": 1, "patch": "@@"},
                ],
            )
        if path == "/repos/octo/demo/git/trees/merge_base_sha":
            return httpx.Response(
                200,
                json={
                    "sha": "merge_base_sha",
                    "truncated": False,
                    "tree": [
                        {"path": "src/auth.ts", "mode": "100644", "type": "blob", "sha": "blob_auth_v1", "size": 40},
                        {"path": "src/checkout.ts", "mode": "100644", "type": "blob", "sha": "blob_checkout", "size": 60},
                        {"path": "src/old.ts", "mode": "100644", "type": "blob", "sha": "blob_old", "size": 24},
                        {"path": "src/dead.ts", "mode": "100644", "type": "blob", "sha": "blob_deleted", "size": 25},
                        {"path": "package.json", "mode": "100644", "type": "blob", "sha": "blob_pkg", "size": 16},
                        {"path": ".env", "mode": "100644", "type": "blob", "sha": "blob_env", "size": 30},
                        {"path": "node_modules/lib/index.js", "mode": "100644", "type": "blob", "sha": "blob_env", "size": 30},
                    ],
                },
            )
        if path == "/repos/octo/demo/git/trees/head_sha":
            return httpx.Response(
                200,
                json={
                    "sha": "head_sha",
                    "truncated": False,
                    "tree": [
                        {"path": "src/auth.ts", "mode": "100644", "type": "blob", "sha": "blob_auth_v2", "size": 60},
                        {"path": "src/checkout.ts", "mode": "100644", "type": "blob", "sha": "blob_checkout", "size": 60},
                        {"path": "src/new.ts", "mode": "100644", "type": "blob", "sha": "blob_new", "size": 24},
                        {"path": "package.json", "mode": "100644", "type": "blob", "sha": "blob_pkg", "size": 16},
                    ],
                },
            )
        if path.startswith("/repos/octo/demo/git/blobs/"):
            sha = path.rsplit("/", 1)[-1]
            blob_calls.append(sha)
            return httpx.Response(
                200,
                json={"sha": sha, "encoding": "base64", "content": blobs[sha], "size": 50},
            )
        return httpx.Response(404, json={"message": "Not Found"})

    client, fetcher = _build_fetcher(test_settings, httpx.MockTransport(handler))
    async with client:
        snapshot = await fetcher.fetch_pr_snapshot(
            installation_id=100,
            owner="octo",
            repository="demo",
            pull_request_number=5,
            user_token="ghu_user",
        )

    assert snapshot.source == "github"
    assert snapshot.repository == "octo/demo"
    assert snapshot.base_ref == "merge_base_sha"
    assert snapshot.target_base_ref == "target_base_sha"
    assert snapshot.head_ref == "head_sha"
    assert snapshot.metadata.snapshot_complete is True
    assert snapshot.metadata.comparison_mode == "merge_base"
    assert "src/checkout.ts" in snapshot.base_files
    assert "src/checkout.ts" in snapshot.head_files
    assert "src/dead.ts" in snapshot.base_files
    assert "src/dead.ts" not in snapshot.head_files
    assert "src/old.ts" in snapshot.base_files
    assert "src/new.ts" in snapshot.head_files
    assert ".env" not in snapshot.base_files
    assert "node_modules/lib/index.js" not in snapshot.base_files
    # Unchanged shared blobs (checkout.ts, package.json) must only be fetched once
    assert blob_calls.count("blob_checkout") == 1
    assert blob_calls.count("blob_pkg") == 1
    assert "blob_env" not in blob_calls


@pytest.mark.asyncio
async def test_truncated_tree_marks_incomplete_and_fetches_changed_files_via_contents(
    test_settings: Settings,
) -> None:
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
                            "repository_selection": "all",
                            "account": {"id": 1, "login": "octo", "type": "User"},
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
                            "id": 1,
                            "name": "demo",
                            "full_name": "octo/demo",
                            "owner": {"login": "octo"},
                            "private": False,
                            "default_branch": "main",
                            "size": 50,
                            "html_url": "https://github.com/octo/demo",
                        }
                    ]
                },
            )
        if path == "/app/installations/100/access_tokens":
            return httpx.Response(
                201,
                json={"token": "ghs_inst", "expires_at": "2099-01-01T00:00:00Z"},
            )
        if path == "/repos/octo/demo/pulls/2":
            return httpx.Response(
                200,
                json={
                    "number": 2,
                    "title": "PR",
                    "state": "open",
                    "changed_files": 1,
                    "base": {"ref": "main", "sha": "b_sha", "repo": {"full_name": "octo/demo"}},
                    "head": {"ref": "feat", "sha": "h_sha", "repo": {"full_name": "octo/demo"}},
                },
            )
        if path == "/repos/octo/demo/compare/b_sha...h_sha":
            return httpx.Response(200, json={"merge_base_commit": {"sha": "b_sha"}})
        if path == "/repos/octo/demo/pulls/2/files":
            return httpx.Response(
                200,
                json=[{"filename": "src/missing.ts", "status": "modified", "patch": "@@"}],
            )
        if path == "/repos/octo/demo/git/trees/b_sha":
            return httpx.Response(200, json={"sha": "b_sha", "truncated": True, "tree": []})
        if path == "/repos/octo/demo/git/trees/h_sha":
            return httpx.Response(200, json={"sha": "h_sha", "truncated": True, "tree": []})
        if path == "/repos/octo/demo/contents/src/missing.ts":
            ref = request.url.params.get("ref")
            content = encode_b64("const a = 1;" if ref == "b_sha" else "const a = 2;")
            return httpx.Response(
                200,
                json={"type": "file", "encoding": "base64", "content": content, "size": 12},
            )
        return httpx.Response(404, json={"message": "Not Found"})

    client, fetcher = _build_fetcher(test_settings, httpx.MockTransport(handler))
    async with client:
        snapshot = await fetcher.fetch_pr_snapshot(
            installation_id=100,
            owner="octo",
            repository="demo",
            pull_request_number=2,
            user_token="ghu_user",
        )

    assert snapshot.metadata.tree_truncated is True
    assert snapshot.metadata.snapshot_complete is False
    assert snapshot.base_files["src/missing.ts"] == "const a = 1;"
    assert snapshot.head_files["src/missing.ts"] == "const a = 2;"


@pytest.mark.asyncio
async def test_repository_size_limit_rejects_oversized_repo(test_settings: Settings) -> None:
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
                            "repository_selection": "all",
                            "account": {"id": 1, "login": "octo", "type": "User"},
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
                            "id": 1,
                            "name": "huge-repo",
                            "full_name": "octo/huge-repo",
                            "owner": {"login": "octo"},
                            "private": False,
                            "default_branch": "main",
                            "size": 100_000,  # ~97 MB > MAX_REPOSITORY_SIZE_MB (5 MB)
                            "html_url": "https://github.com/octo/huge-repo",
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"message": "Not Found"})

    client, fetcher = _build_fetcher(test_settings, httpx.MockTransport(handler))
    async with client:
        with pytest.raises(RepositorySizeLimitError, match="MAX_REPOSITORY_SIZE_MB"):
            await fetcher.fetch_pr_snapshot(
                installation_id=100,
                owner="octo",
                repository="huge-repo",
                pull_request_number=1,
                user_token="ghu_user",
            )
