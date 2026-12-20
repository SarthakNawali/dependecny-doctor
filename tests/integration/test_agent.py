"""Exercise the real agent and model adapter offline, including tool dispatch."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from google import genai
from google.genai import types

from backend.config import Settings
from backend.main import create_app
from backend.models.analysis_report import AnalysisReport
from cloud.agents import doctor_agent
from cloud.agents.evidence import index_cases
from cloud.agents.tools import build_tools
from cloud.dependencies import ServiceContainer
from cloud.main import create_app as create_cloud_app
from scripts.create_demo import create_demo

SHARED = Path(__file__).resolve().parents[2] / "shared"
ADVICE = {
    "case_id": 1,
    "code": "removed_field",
    "root_cause": "The consumer still reads `email` from `user`.",
    "suggested_fix": "Read `address` after confirming the values are equivalent.",
    "regression_test": "Assert the consumer returns the expected email address.",
}


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        AI_ENABLED=True,
        GEMINI_API_KEY="test-gemini-key",
        GEMINI_MODEL_ID="gemini-3.5-flash-lite",
    )


@pytest.fixture
def snapshot():
    return json.loads((SHARED / "examples/github-analysis.json").read_text())


@pytest.fixture
def report():
    return AnalysisReport.model_validate_json(
        (SHARED / "examples/analysis-report.json").read_bytes()
    )


@pytest.fixture
async def client(settings):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(settings)),
        base_url="http://localhost",
    ) as session:
        yield session


async def test_strands_gemini_stream(monkeypatch, client, snapshot):
    calls = []
    closed = {"aclose": False, "close": False}

    class FakeModels:
        async def generate_content_stream(self, **kwargs):
            calls.append(kwargs)
            turn = len(calls)
            if turn == 1:
                name, args = "inspect_diff", {"case_id": 1}
            else:
                name, args = "AgentOutput", {"findings": [ADVICE]}

            async def _stream():
                yield SimpleNamespace(
                    candidates=[
                        SimpleNamespace(
                            content=SimpleNamespace(
                                parts=[
                                    types.Part(
                                        function_call=types.FunctionCall(
                                            name=name, args=args
                                        )
                                    )
                                ]
                            ),
                            finish_reason="STOP",
                        )
                    ],
                    usage_metadata=None,
                )

            return _stream()

    class FakeAio:
        def __init__(self):
            self.models = FakeModels()

        async def aclose(self):
            closed["aclose"] = True

    class FakeClient:
        def __init__(self, **kwargs):
            self.init_kwargs = kwargs
            self.aio = FakeAio()

        def close(self):
            closed["close"] = True

    monkeypatch.setattr(genai, "Client", FakeClient)
    snapshot["head_files"]["src/user.ts"] += " // private-comment"
    static = await client.post("/analyze/github", json=snapshot)
    assert not calls
    response = await client.post("/agent/diagnose", json=snapshot)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    ai = result.pop("ai")
    assert result == static.json()
    assert ai["status"] == "ok"
    assert ai["findings"] == [
        {
            **ADVICE,
            "source": "src/user.ts",
            "path": "src/profile.ts",
            "line": 2,
            "symbol": "user",
            "field": "email",
            "evidence": "user no longer returns email",
            "code_example": "result.email → result.address (verify equivalent meaning)",
        }
    ]
    assert len(calls) == 2
    assert calls[0]["model"] == "gemini-3.5-flash-lite"
    assert "function_response" in str(calls[1]["contents"]) or "inspect_diff" in str(
        calls[1]["contents"]
    )
    assert "private-comment" not in str(calls)
    assert "export function" not in str(calls)
    assert closed == {"aclose": True, "close": True}


def test_six_scoped_tools(report):
    tools = build_tools(index_cases(report), report)
    results = {t.tool_name: json.loads(t(case_id=1)) for t in tools}
    assert results["inspect_code"]["declaration"]["name"] == "user"
    assert results["inspect_diff"]["removed_fields"] == ["email"]
    assert results["inspect_dependencies"]["consumer_count"] == 2
    assert results["diagnose_failure"]["risk"] == "high"
    assert results["suggest_fix"]["candidates"] == ["address"]
    assert results["suggest_tests"]["target"] == "profile.ts"
    assert all(t(case_id=0) == "Unknown case ID." for t in tools)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"findings": []},
        {"findings": [ADVICE, ADVICE]},
        {"findings": [{**ADVICE, "case_id": 0}]},
        {"findings": [{**ADVICE, "case_id": "1"}]},
        {"findings": [{**ADVICE, "path": "src/fake.ts"}]},
        {"findings": [{**ADVICE, "code": "missing_export"}]},
        {"findings": [{**ADVICE, "suggested_fix": "Replace with `madeUp`."}]},
        {"findings": [{**ADVICE, "root_cause": "See `email` in src/unrelated.ts"}]},
        {"findings": [{**ADVICE, "root_cause": "The database connection failed."}]},
        {"findings": [{**ADVICE, "suggested_fix": "Use inventedFunction()"}]},
        {"findings": [{**ADVICE, "regression_test": "  "}]},
    ],
)
async def test_reject_fabricated_or_malformed_advice(
    monkeypatch, bad, report, settings
):
    monkeypatch.setattr(doctor_agent, "invoke", AsyncMock(return_value=bad))
    result = await doctor_agent.diagnose(report, settings)
    assert result.status == "invalid_response"
    assert not result.findings


@pytest.mark.parametrize(
    "error",
    [
        ImportError("no SDK"),
        ValueError("Missing Gemini configuration"),
        RuntimeError("private-token"),
    ],
)
async def test_keep_static_analysis_on_failure(
    monkeypatch, client, snapshot, error, caplog
):
    monkeypatch.setattr(doctor_agent, "invoke", AsyncMock(side_effect=error))
    response = await client.post("/agent/diagnose?focus=src/user.ts", json=snapshot)
    assert response.status_code == 200
    data = response.json()
    assert data["ai"] == {"status": "unavailable", "findings": []}
    assert data["analysis"]["risk"] == "high"
    assert data["graph"]["focus"]["path"] == "src/user.ts"
    assert "private-token" not in response.text + caplog.text


async def test_timeout_cancels_invocation(monkeypatch, settings, report):
    async def stall(*args):
        await asyncio.sleep(10)

    settings.AI_TIMEOUT_SECONDS = 0.01
    monkeypatch.setattr(doctor_agent, "invoke", stall)
    result = await doctor_agent.diagnose(report, settings)
    assert result.status == "timeout" and not result.findings


async def test_disabled_and_empty_skip_agent(monkeypatch, settings, report):
    invoke = AsyncMock()
    monkeypatch.setattr(doctor_agent, "invoke", invoke)
    settings.AI_ENABLED = False
    assert (await doctor_agent.diagnose(report, settings)).status == "disabled"
    settings.AI_ENABLED = True
    report.changes.clear()
    assert (await doctor_agent.diagnose(report, settings)).status == "no_changes"
    invoke.assert_not_awaited()


async def test_local_agent_and_offline_fallback(
    client, settings, monkeypatch, tmp_path
):
    monkeypatch.setattr("scripts.create_demo.mkdtemp", lambda **kwargs: str(tmp_path))
    payload = {"repository_path": str(create_demo())}
    static = await client.post("/analyze/local", json=payload)
    invoke = AsyncMock(
        return_value={
            "findings": [
                {
                    **ADVICE,
                    "root_cause": "The consumer still reads `email` from `requireUser`.",
                }
            ]
        }
    )
    monkeypatch.setattr(doctor_agent, "invoke", invoke)
    result = (await client.post("/agent/diagnose", json=payload)).json()
    ai = result.pop("ai")
    assert result == static.json()
    assert ai["status"] == "ok"
    assert ai["findings"][0]["path"] == "src/checkout.ts"
    settings.AI_ENABLED = False
    offline = (await client.post("/agent/diagnose", json=payload)).json()
    assert offline.pop("ai")["status"] == "disabled"
    assert offline == static.json()
    invoke.assert_awaited_once()


async def test_local_agent_rejects_remote_call(settings, snapshot):
    transport = httpx.ASGITransport(
        app=create_app(settings), client=("192.0.2.1", 1250)
    )
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost"
    ) as client:
        response = await client.post("/agent/diagnose", json=snapshot)
    assert response.status_code == 403


async def test_cloud_requires_authenticated_session(test_settings, monkeypatch):
    services = ServiceContainer.create(settings=test_settings)
    invoke = AsyncMock()
    monkeypatch.setattr(doctor_agent, "invoke", invoke)
    try:
        transport = httpx.ASGITransport(
            app=create_cloud_app(settings=test_settings, services=services)
        )
        async with httpx.AsyncClient(
            transport=transport, base_url="http://localhost"
        ) as client:
            response = await client.post(
                "/agent/diagnose",
                json={"owner": "octo", "repository": "demo", "pull_request_number": 1},
            )
        assert response.status_code == 401
        invoke.assert_not_awaited()
    finally:
        await services.close()


def test_diagnosis_contract():
    from cloud.agents.response_validator import DiagnosisResponse

    schema = json.loads((SHARED / "schemas/diagnosis-response.json").read_text())
    assert schema == DiagnosisResponse.model_json_schema(mode="serialization")


async def test_unconfirmed_change_is_review_only(monkeypatch, settings, report):
    report.impacts.clear()
    advice = {
        **ADVICE,
        "code": "review",
        "root_cause": "Review the changed `user` return value.",
    }
    monkeypatch.setattr(
        doctor_agent, "invoke", AsyncMock(return_value={"findings": [advice]})
    )
    result = await doctor_agent.diagnose(report, settings)
    finding = result.findings[0]
    assert finding.path == finding.source == "user.ts"
    assert finding.code == "review"
    assert finding.code_example is None
    monkeypatch.setattr(
        doctor_agent, "invoke", AsyncMock(return_value={"findings": [ADVICE]})
    )
    assert (await doctor_agent.diagnose(report, settings)).status == "invalid_response"


def test_case_budget_prioritizes_consumer_evidence(report):
    from cloud.agents.evidence import MAX_CASES

    site = report.impacts[1].evidence[0]
    report.impacts[1].evidence = [
        site.model_copy(update={"line": n}) for n in range(1, 50)
    ]
    cases = index_cases(report)
    assert len(cases) == MAX_CASES
    assert all(
        case.evidence and case.evidence.line == key for key, case in cases.items()
    )


async def test_missing_gemini_key_returns_unavailable(report):
    bad_settings = Settings(_env_file=None, AI_ENABLED=True, GEMINI_API_KEY="")
    result = await doctor_agent.diagnose(report, bad_settings)
    assert result.status == "unavailable"
    assert not result.findings

