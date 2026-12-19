"""End-to-end integration tests connecting GitHub PR snapshots to Developer 1's core engine."""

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
async def test_synthetic_ts_repo_through_github_snapshot_and_core_engine(
    test_settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    blobs = {
        "b_auth_base": encode_b64("export function getUser() {\n  return { user_id: 1 };\n}\n"),
        "b_auth_head": encode_b64("export function getUser() {\n  return { customer_id: 1 };\n}\n"),
        "b_checkout": encode_b64(
            "import { getUser } from './auth';\nexport function checkout() { return getUser().user_id; }\n"
        ),
        "b_profile": encode_b64(
            "import { getUser } from './auth';\nexport function profile() { return getUser().user_id; }\n"
        ),
        "b_orders": encode_b64(
            "import { checkout } from './checkout';\nexport function orders() { return checkout(); }\n"
        ),
        "b_dashboard": encode_b64(
            "import { profile } from './profile';\nexport function dashboard() { return profile(); }\n"
        ),
        "b_email": encode_b64("export function sendWelcome(to: string) { return to; }\n"),
    }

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
                            "name": "synth-shop",
                            "full_name": "octo/synth-shop",
                            "owner": {"login": "octo"},
                            "private": True,
                            "default_branch": "main",
                            "size": 60,
                            "html_url": "https://github.com/octo/synth-shop",
                        }
                    ]
                },
            )
        if path == "/app/installations/100/access_tokens":
            return httpx.Response(
                201,
                json={"token": "ghs_inst", "expires_at": "2099-01-01T00:00:00Z"},
            )
        if path == "/repos/octo/synth-shop/pulls/12":
            return httpx.Response(
                200,
                json={
                    "number": 12,
                    "title": "Rename user_id to customer_id in getUser",
                    "state": "open",
                    "changed_files": 1,
                    "base": {"ref": "main", "sha": "target_sha", "repo": {"full_name": "octo/synth-shop"}},
                    "head": {"ref": "feat/customer-id", "sha": "head_sha", "repo": {"full_name": "octo/synth-shop"}},
                },
            )
        if path == "/repos/octo/synth-shop/compare/target_sha...head_sha":
            return httpx.Response(200, json={"merge_base_commit": {"sha": "base_sha"}})
        if path == "/repos/octo/synth-shop/pulls/12/files":
            return httpx.Response(
                200,
                json=[{"filename": "src/auth.ts", "status": "modified", "additions": 1, "deletions": 1, "patch": "@@"}],
            )
        if path == "/repos/octo/synth-shop/git/trees/base_sha":
            return httpx.Response(
                200,
                json={
                    "sha": "base_sha",
                    "truncated": False,
                    "tree": [
                        {"path": "src/auth.ts", "mode": "100644", "type": "blob", "sha": "b_auth_base"},
                        {"path": "src/checkout.ts", "mode": "100644", "type": "blob", "sha": "b_checkout"},
                        {"path": "src/profile.ts", "mode": "100644", "type": "blob", "sha": "b_profile"},
                        {"path": "src/orders.ts", "mode": "100644", "type": "blob", "sha": "b_orders"},
                        {"path": "src/dashboard.ts", "mode": "100644", "type": "blob", "sha": "b_dashboard"},
                        {"path": "src/email.ts", "mode": "100644", "type": "blob", "sha": "b_email"},
                    ],
                },
            )
        if path == "/repos/octo/synth-shop/git/trees/head_sha":
            return httpx.Response(
                200,
                json={
                    "sha": "head_sha",
                    "truncated": False,
                    "tree": [
                        {"path": "src/auth.ts", "mode": "100644", "type": "blob", "sha": "b_auth_head"},
                        {"path": "src/checkout.ts", "mode": "100644", "type": "blob", "sha": "b_checkout"},
                        {"path": "src/profile.ts", "mode": "100644", "type": "blob", "sha": "b_profile"},
                        {"path": "src/orders.ts", "mode": "100644", "type": "blob", "sha": "b_orders"},
                        {"path": "src/dashboard.ts", "mode": "100644", "type": "blob", "sha": "b_dashboard"},
                        {"path": "src/email.ts", "mode": "100644", "type": "blob", "sha": "b_email"},
                    ],
                },
            )
        if path.startswith("/repos/octo/synth-shop/git/blobs/"):
            sha = path.rsplit("/", 1)[-1]
            return httpx.Response(
                200,
                json={"sha": sha, "encoding": "base64", "content": blobs[sha]},
            )
        return httpx.Response(404)

    backend_app = create_analysis_app()
    services = ServiceContainer.create(
        settings=test_settings,
        api_transport=httpx.MockTransport(api_handler),
        engine_transport=httpx.ASGITransport(app=backend_app),
    )
    session = services.session_manager.create_session(
        user=GitHubUserInfo(id=1, login="octo"),
        access_token="ghu_octo",
    )
    cloud_app = create_app(settings=test_settings, services=services)
    headers = {"Authorization": f"Bearer {session.session_id}"}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=cloud_app),
            base_url="http://testserver",
        ) as client:
            # 1. Generate snapshot without supplying installation_id (auto-resolved)
            snap_resp = await client.post(
                "/github/snapshot",
                json={"owner": "octo", "repository": "synth-shop", "pull_request_number": 12},
                headers=headers,
            )
            assert snap_resp.status_code == 200
            assert snap_resp.headers["Cache-Control"] == "no-store"

            # 2. Run full orchestrated analysis via POST /github/analyze
            analyze_resp = await client.post(
                "/github/analyze",
                json={
                    "owner": "octo",
                    "repository": "synth-shop",
                    "pull_request_number": 12,
                    "focus": "src/auth.ts",
                },
                headers=headers,
            )
            assert analyze_resp.status_code == 200
            assert analyze_resp.headers["Cache-Control"] == "no-store"
            data = analyze_resp.json()

            assert data["source"] == "github"
            assert data["repository"] == "octo/synth-shop"
            assert data["pull_request_number"] == 12
            assert data["analysis"]["risk"] == "high"
            assert data["analysis"]["direct_files"] == ["src/checkout.ts", "src/profile.ts"]
            assert data["analysis"]["indirect_files"] == ["src/dashboard.ts", "src/orders.ts"]
            assert data["analysis"]["blast_radius"] == 4
            assert "src/email.ts" not in data["analysis"]["direct_files"]
            assert "src/email.ts" not in data["analysis"]["indirect_files"]
            assert data["graph"]["focus"]["dependents"]["direct"] == [
                "src/checkout.ts",
                "src/profile.ts",
            ]
            assert data["graph"]["focus"]["dependents"]["indirect"] == [
                "src/dashboard.ts",
                "src/orders.ts",
            ]
            # Confirm source code is not returned inside /github/analyze response
            assert "base_files" not in data
            assert "head_files" not in data

            # The diagnosis must use this authorized PR and keep the static result intact.
            async def advise(settings, report, cases):
                assert cases[1].evidence.field == "user_id"
                return {"findings": [{
                    "case_id": 1, "code": "removed_field",
                    "root_cause": "A caller still reads `user_id`.",
                    "suggested_fix": "Check if `customer_id` is equivalent.",
                    "regression_test": "Assert the checkout receives the expected ID.",
                }]}

            test_settings.AI_ENABLED = True
            monkeypatch.setattr("cloud.agents.doctor_agent.invoke", advise)
            diagnosis = await client.post(
                "/agent/diagnose",
                json={"owner": "octo", "repository": "synth-shop", "pull_request_number": 12,
                      "focus": "src/auth.ts"},
                headers=headers,
            )
            assert diagnosis.status_code == 200
            enriched = diagnosis.json()
            assert enriched.pop("ai")["findings"][0]["field"] == "user_id"
            assert enriched == data
    finally:
        await services.close()


@pytest.mark.asyncio
async def test_analyze_blocks_incomplete_snapshot_with_422(test_settings: Settings) -> None:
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
                            "size": 10,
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
        if path == "/repos/octo/demo/pulls/1":
            return httpx.Response(
                200,
                json={
                    "number": 1,
                    "title": "Truncated",
                    "state": "open",
                    "changed_files": 0,
                    "base": {"ref": "main", "sha": "b1", "repo": {"full_name": "octo/demo"}},
                    "head": {"ref": "f1", "sha": "h1", "repo": {"full_name": "octo/demo"}},
                },
            )
        if path == "/repos/octo/demo/compare/b1...h1":
            return httpx.Response(200, json={"merge_base_commit": {"sha": "mb1"}})
        if path == "/repos/octo/demo/pulls/1/files":
            return httpx.Response(200, json=[])
        if path.startswith("/repos/octo/demo/git/trees/"):
            return httpx.Response(200, json={"sha": "t", "truncated": True, "tree": []})
        return httpx.Response(404)

    services = ServiceContainer.create(
        settings=test_settings,
        api_transport=httpx.MockTransport(api_handler),
    )
    session = services.session_manager.create_session(
        user=GitHubUserInfo(id=1, login="octo"),
        access_token="ghu_octo",
    )
    app = create_app(settings=test_settings, services=services)
    headers = {"Authorization": f"Bearer {session.session_id}"}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            resp = await client.post(
                "/github/analyze",
                json={"owner": "octo", "repository": "demo", "pull_request_number": 1},
                headers=headers,
            )
            assert resp.status_code == 422
            assert resp.json()["error"] == "snapshot_validation_error"
    finally:
        await services.close()
