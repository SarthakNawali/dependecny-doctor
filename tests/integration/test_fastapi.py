"""HTTP tests for the local analysis service, with no external calls."""

import json
from pathlib import Path
from subprocess import CalledProcessError, run

import httpx
import pytest

from backend.main import create_app
from backend.models.api import AnalysisResponse, analysis_request
from backend.routes import local

SHARED = Path(__file__).resolve().parents[2] / "shared"


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=create_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost"
    ) as session:
        yield session


@pytest.fixture
def snapshot():
    return json.loads((SHARED / "examples/github-analysis.json").read_text())


def git(path, *args):
    return run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.email=app@example.invalid",
            "-c",
            "user.name=Test",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
    )


async def test_health_and_api_docs(client):
    health = await client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    docs = (await client.get("/openapi.json")).json()
    for path in ("/analyze/local", "/analyze/github"):
        responses = docs["paths"][path]["post"]["responses"]
        assert {"200", "404", "422", "500"} <= responses.keys()
        assert responses["422"]["content"]["application/json"]["schema"][
            "$ref"
        ].endswith("ErrorResponse")


async def test_working_tree_and_staged_deletion(client, tmp_path):
    git(tmp_path, "init", "-q")
    lib = tmp_path / "lib.ts"
    lib.write_text("export const f=()=>({id:1});")
    (tmp_path / "app.ts").write_text("import {f} from './lib'; f().id")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    lib.write_text("export const f=()=>({name:1});")
    git(tmp_path, "add", "lib.ts")
    lib.write_text("export const f=()=>({email:1});")
    (tmp_path / "other.ts").write_text("import './app'")
    payload = {"repository_path": str(tmp_path)}
    response = await client.post("/analyze/local?focus=lib.ts", json=payload)
    assert response.status_code == 200
    result = AnalysisResponse.model_validate(response.json())
    assert result.source == "local" and result.repository == tmp_path.name
    assert result.analysis.risk == "high"
    assert result.analysis.changes[0].symbols[0].added_fields == ["email"]
    assert result.graph.focus.dependents.indirect == ["other.ts"]
    assert result.analysis.blast_radius == 2
    assert str(tmp_path) not in response.text
    git(tmp_path, "rm", "-f", "lib.ts")
    result = (await client.post("/analyze/local", json=payload)).json()
    assert result["analysis"]["impacts"][0]["evidence"][0]["code"] == "missing_module"
    assert "lib.ts" not in [node["id"] for node in result["graph"]["nodes"]]


async def test_github_example(client, snapshot, monkeypatch):
    def fail(*args):
        pytest.fail("GitHub requests must not open a local repository")

    monkeypatch.setattr(local, "load_local_snapshot", fail)
    response = await client.post(
        "/analyze/github", json=snapshot, params={"focus": "src/user.ts"}
    )
    assert response.status_code == 200
    result = AnalysisResponse.model_validate(response.json())
    assert result.pull_request_number == 7 and result.source == "github"
    assert result.graph.focus.dependents.direct == ["src/profile.ts"]
    assert result.analysis.indirect_files == ["src/app.ts"]
    assert result.analysis.risk == "high" and result.analysis.blast_radius == 2
    assert result.analysis.impacts[1].evidence[0].field == "email"
    assert "base_files" not in response.text and "return {" not in response.text


async def test_partial_snapshot_keeps_graph_and_report_consistent(client, snapshot):
    snapshot["metadata"].update(
        snapshot_complete=False,
        files_truncated=True,
        warnings=["Partial tree"],
        head_files_count=2,
    )
    del snapshot["head_files"]["src/user.ts"]
    response = await client.post("/analyze/github", json=snapshot)
    assert response.status_code == 200
    result = response.json()
    assert not result["analysis"]["complete"]
    assert not result["analysis"]["changes"]
    assert result["graph"]["warnings"] == ["Partial tree"]
    assert not any(edge["target"] == "src/user.ts" for edge in result["graph"]["edges"])


@pytest.mark.parametrize("path", ["", "   ", "x\x00y", None, 123])
async def test_invalid_local_body(client, path):
    response = await client.post("/analyze/local", json={"repository_path": path})
    assert response.status_code == 422 and response.json()["error"] == "invalid_request"


async def test_invalid_repo_and_missing_path(client, tmp_path):
    for path, code in [(tmp_path, 400), (tmp_path / "absent", 404)]:
        response = await client.post(
            "/analyze/local", json={"repository_path": str(path)}
        )
        assert response.status_code == code
        assert str(tmp_path) not in response.text


async def test_merge_conflict(client, tmp_path):
    git(tmp_path, "init", "-q")
    path = tmp_path / "file.ts"
    path.write_text("base")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "other")
    path.write_text("other")
    git(tmp_path, "commit", "-qam", "other")
    git(tmp_path, "checkout", "-q", "-")
    path.write_text("main")
    git(tmp_path, "commit", "-qam", "main")
    with pytest.raises(CalledProcessError) as failed:
        git(tmp_path, "merge", "other")
    assert failed.value.returncode == 1
    response = await client.post(
        "/analyze/local", json={"repository_path": str(tmp_path)}
    )
    assert response.status_code == 409 and response.json()["error"] == "merge_conflict"


async def test_nonlocal_client_cannot_scan_disk():
    transport = httpx.ASGITransport(app=create_app(), client=("192.0.2.2", 5000))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost"
    ) as client:
        response = await client.post("/analyze/local", json={"repository_path": "."})
    assert response.status_code == 403


@pytest.mark.parametrize(
    ("key", "invalid"),
    [
        ("source", "local"),
        ("repository", "name"),
        ("head_ref", " "),
        ("pull_request_number", 0),
        ("pull_request_number", "7"),
        ("base_files", {"../x.ts": "x"}),
        ("head_files", {"/etc/test.ts": "test"}),
        ("changed_files", [{"path": "m.ts", "status": "renamed"}]),
        ("changed_files", [{"path": "m.ts", "status": "invalid"}]),
        ("token", "private-token"),
    ],
)
async def test_snapshot_validation_does_not_echo_body(client, snapshot, key, invalid):
    snapshot[key] = invalid
    response = await client.post("/analyze/github", json=snapshot)
    assert response.status_code == 422
    assert set(response.json()) == {"error", "detail"}
    assert "private-token" not in response.text and "return {" not in response.text


async def test_errors_and_limits(client, snapshot):
    for focus, status in (("gone.ts", 404), ("../gone.ts", 422)):
        response = await client.post(
            "/analyze/github", params={"focus": focus}, json=snapshot
        )
        assert response.status_code == status
    malformed = await client.post(
        "/analyze/github",
        headers={"Content-Type": "application/json"},
        content=b'{"secret":',
    )
    assert malformed.status_code == 422 and "secret" not in malformed.text
    snapshot["metadata"]["total_files"] = 999
    assert (await client.post("/analyze/github", json=snapshot)).status_code == 422
    snapshot["metadata"]["total_files"] = 3
    snapshot["head_files"]["src/app.ts"] = "x" * (1024 * 1024 + 1)
    assert (await client.post("/analyze/github", json=snapshot)).status_code == 413


async def test_internal_error_sanitized(client, monkeypatch):
    def fail(path):
        raise RuntimeError("do not disclose")

    monkeypatch.setattr(local, "load_local_snapshot", fail)
    response = await client.post("/analyze/local", json={"repository_path": "."})
    assert response.status_code == 500 and "do not disclose" not in response.text


def test_shared_contracts():
    assert analysis_request.json_schema() == json.loads(
        (SHARED / "schemas/analysis-request.json").read_text()
    )
    assert AnalysisResponse.model_json_schema(mode="serialization") == json.loads(
        (SHARED / "schemas/analysis-response.json").read_text()
    )
    for kind in ("local", "github"):
        analysis_request.validate_json(
            (SHARED / f"examples/{kind}-analysis.json").read_bytes()
        )
