"""Phase 5 mocked backend integration tests for Agentic AI diagnosis."""

import json
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from google.genai.errors import ClientError

from backend.config import Settings
from backend.main import create_app
from cloud.agents import doctor_agent
from cloud.agents.evidence import index_cases
from cloud.agents.prompts import make_prompt
from cloud.auth.permissions import PermissionService
from cloud.dependencies import ServiceContainer
from cloud.github.exceptions import GitHubPermissionError
from cloud.main import create_app as create_cloud_app

CONTROLLED_BASE_FILES = {
    "src/auth.ts": (
        "export function getUser() {\n"
        "  return { user_id: 1 };\n"
        "}\n"
    ),
    "src/checkout.ts": (
        "import { getUser } from './auth';\n"
        "export function checkoutTotal() {\n"
        "  return getUser().user_id * 10;\n"
        "}\n"
    ),
    "src/profile.ts": (
        "import { getUser } from './auth';\n"
        "export function loadProfile() {\n"
        "  return `user-${getUser().user_id}`;\n"
        "}\n"
    ),
    "src/orders.ts": (
        "import { checkoutTotal } from './checkout';\n"
        "export function submitOrder() {\n"
        "  return checkoutTotal();\n"
        "}\n"
    ),
    "src/dashboard.ts": (
        "import { loadProfile } from './profile';\n"
        "export function renderDashboard() {\n"
        "  return loadProfile();\n"
        "}\n"
    ),
    "src/email.ts": (
        "export function sendNotification(to: string) {\n"
        "  return `sent:${to}`;\n"
        "}\n"
    ),
}

CONTROLLED_HEAD_AUTH = (
    "export function getUser() {\n"
    "  return { customer_id: 1 };\n"
    "}\n"
)


@pytest.fixture
def ai_settings():
    return Settings(
        _env_file=None,
        AI_ENABLED=True,
        GEMINI_API_KEY="test-gemini-key",
        GEMINI_MODEL_ID="gemini-3.5-flash-lite",
    )


@pytest.mark.parametrize(
    ("status_code", "status_text"),
    [(403, "PERMISSION_DENIED"), (429, "RESOURCE_EXHAUSTED"), (400, "INVALID_ARGUMENT")],
)
async def test_gemini_client_errors_preserve_static_analysis(
    monkeypatch, ai_settings, status_code, status_text
):
    err = ClientError(
        status_code,
        {"error": {"code": status_code, "message": f"Simulated {status_text}", "status": status_text}},
    )
    monkeypatch.setattr(doctor_agent, "invoke", AsyncMock(side_effect=err))

    head_files = {**CONTROLLED_BASE_FILES, "src/auth.ts": CONTROLLED_HEAD_AUTH}
    payload = {
        "source": "github",
        "repository": "example/shop",
        "pull_request_number": 5,
        "base_ref": "base_sha",
        "head_ref": "head_sha",
        "target_base_ref": "target_sha",
        "changed_files": [{"path": "src/auth.ts", "status": "modified"}],
        "base_files": CONTROLLED_BASE_FILES,
        "head_files": head_files,
        "metadata": {
            "total_files": len(CONTROLLED_BASE_FILES),
            "base_files_count": len(CONTROLLED_BASE_FILES),
            "head_files_count": len(head_files),
            "changed_files_count": 1,
            "snapshot_complete": True,
            "warnings": [],
        },
    }

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(ai_settings)),
        base_url="http://localhost",
    ) as client:
        response = await client.post("/agent/diagnose", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["ai"] == {"status": "unavailable", "findings": []}
    assert body["analysis"]["risk"] == "high"
    assert body["analysis"]["direct_files"] == ["src/checkout.ts", "src/profile.ts"]
    assert body["analysis"]["indirect_files"] == ["src/dashboard.ts", "src/orders.ts"]


async def test_controlled_six_file_ai_diagnosis_preserves_graph_and_findings(
    monkeypatch, ai_settings
):
    async def fake_invoke(settings, report, cases):
        assert 1 in cases
        return {
            "findings": [
                {
                    "case_id": 1,
                    "code": "removed_field",
                    "root_cause": "Consumer still reads `user_id` from `getUser`.",
                    "suggested_fix": "Update reads to `customer_id` after verifying equivalence.",
                    "regression_test": "Assert checkoutTotal computes expected value using customer_id.",
                }
            ]
        }

    monkeypatch.setattr(doctor_agent, "invoke", fake_invoke)
    head_files = {**CONTROLLED_BASE_FILES, "src/auth.ts": CONTROLLED_HEAD_AUTH}
    payload = {
        "source": "github",
        "repository": "example/shop",
        "pull_request_number": 5,
        "base_ref": "base_sha",
        "head_ref": "head_sha",
        "target_base_ref": "target_sha",
        "changed_files": [{"path": "src/auth.ts", "status": "modified"}],
        "base_files": CONTROLLED_BASE_FILES,
        "head_files": head_files,
        "metadata": {
            "total_files": len(CONTROLLED_BASE_FILES),
            "base_files_count": len(CONTROLLED_BASE_FILES),
            "head_files_count": len(head_files),
            "changed_files_count": 1,
            "snapshot_complete": True,
            "warnings": [],
        },
    }

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(ai_settings)),
        base_url="http://localhost",
    ) as client:
        response = await client.post("/agent/diagnose", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert len(body["graph"]["nodes"]) == 6
    assert len(body["graph"]["edges"]) == 4
    assert body["analysis"]["blast_radius"] == 4
    assert body["ai"]["status"] == "ok"
    assert body["ai"]["findings"][0]["field"] == "user_id"
    assert body["ai"]["findings"][0]["code_example"] == (
        "result.user_id → result.customer_id (verify equivalent meaning)"
    )


async def test_incomplete_snapshot_preserves_warnings_alongside_ai(monkeypatch, ai_settings):
    monkeypatch.setattr(
        doctor_agent,
        "invoke",
        AsyncMock(
            return_value={
                "findings": [
                    {
                        "case_id": 1,
                        "code": "review",
                        "root_cause": "Review modified `getUser` contract.",
                        "suggested_fix": "Verify callers of `getUser` manually.",
                        "regression_test": "Add test coverage for getUser return fields.",
                    }
                ]
            }
        ),
    )

    payload = {
        "source": "github",
        "repository": "example/shop",
        "pull_request_number": 9,
        "base_ref": "base_sha",
        "head_ref": "head_sha",
        "target_base_ref": "target_sha",
        "changed_files": [{"path": "src/auth.ts", "status": "modified"}],
        "base_files": {"src/auth.ts": CONTROLLED_BASE_FILES["src/auth.ts"]},
        "head_files": {"src/auth.ts": CONTROLLED_HEAD_AUTH},
        "metadata": {
            "total_files": 1,
            "base_files_count": 1,
            "head_files_count": 1,
            "changed_files_count": 1,
            "snapshot_complete": False,
            "warnings": ["Excluded unsupported or non-source changed file 'package-lock.json'."],
        },
    }

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(ai_settings)),
        base_url="http://localhost",
    ) as client:
        response = await client.post("/agent/diagnose", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["analysis"]["complete"] is False
    assert any("package-lock.json" in issue["message"] for issue in body["analysis"]["issues"])
    assert body["ai"]["status"] == "ok"


async def test_sensitive_files_excluded_from_local_agent_snapshot(
    monkeypatch, ai_settings, tmp_path: Path
):
    repo = tmp_path / "local-repo"
    repo.mkdir()
    (repo / "src").mkdir()
    (repo / "src/auth.ts").write_text(CONTROLLED_BASE_FILES["src/auth.ts"], encoding="utf-8")
    (repo / ".env").write_text("GEMINI_API_KEY=super-secret-value\n", encoding="utf-8")
    (repo / "private.pem").write_text("-----BEGIN PRIVATE KEY-----\nsecret\n", encoding="utf-8")

    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True)
    subprocess.run(["git", "add", "src/auth.ts"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    (repo / "src/auth.ts").write_text(CONTROLLED_HEAD_AUTH, encoding="utf-8")

    captured_prompts = []

    async def capture_invoke(settings, report, cases):
        captured_prompts.append(make_prompt(report, cases))
        return {
            "findings": [
                {
                    "case_id": 1,
                    "code": "review",
                    "root_cause": "Review changed `getUser` return object.",
                    "suggested_fix": "Verify callers of `getUser`.",
                    "regression_test": "Test getUser output contract.",
                }
            ]
        }

    monkeypatch.setattr(doctor_agent, "invoke", capture_invoke)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(ai_settings)),
        base_url="http://localhost",
    ) as client:
        response = await client.post("/agent/diagnose", json={"repository_path": str(repo)})

    assert response.status_code == 200
    assert captured_prompts
    assert "super-secret-value" not in captured_prompts[0]
    assert "BEGIN PRIVATE KEY" not in captured_prompts[0]
    assert ".env" not in json.dumps(response.json())


async def test_cloud_agent_denies_unauthorized_repo(test_settings, monkeypatch):
    services = ServiceContainer.create(settings=test_settings)
    invoke = AsyncMock()
    monkeypatch.setattr(doctor_agent, "invoke", invoke)
    monkeypatch.setattr(
        PermissionService,
        "authenticate_session",
        AsyncMock(return_value=(object(), "user-token")),
    )
    monkeypatch.setattr(
        services.permission_service,
        "authorize_repository",
        AsyncMock(side_effect=GitHubPermissionError("No access to private repo")),
    )

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(
                app=create_cloud_app(settings=test_settings, services=services)
            ),
            base_url="http://localhost",
        ) as client:
            response = await client.post(
                "/agent/diagnose",
                headers={"Authorization": "Bearer valid-session"},
                json={"owner": "secret", "repository": "private-repo", "pull_request_number": 1},
            )
        assert response.status_code == 403
        invoke.assert_not_awaited()
    finally:
        await services.close()
