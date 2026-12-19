"""Controlled 6-file TypeScript fixture verification for local and GitHub analysis."""

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import create_app

BASE_FILES = {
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

HEAD_AUTH_TS = (
    "export function getUser() {\n"
    "  return { customer_id: 1 };\n"
    "}\n"
)


def _assert_expected_six_file_graph(payload: dict, expected_source: str) -> None:
    assert payload["source"] == expected_source
    graph = payload["graph"]
    analysis = payload["analysis"]

    node_ids = sorted(node["id"] for node in graph["nodes"])
    assert node_ids == sorted(BASE_FILES.keys())

    edge_pairs = {(edge["source"], edge["target"]) for edge in graph["edges"]}
    assert edge_pairs == {
        ("src/checkout.ts", "src/auth.ts"),
        ("src/profile.ts", "src/auth.ts"),
        ("src/orders.ts", "src/checkout.ts"),
        ("src/dashboard.ts", "src/profile.ts"),
    }

    assert [c["path"] for c in analysis["changes"]] == ["src/auth.ts"]
    assert analysis["changes"][0]["status"] == "modified"
    assert analysis["direct_files"] == ["src/checkout.ts", "src/profile.ts"]
    assert analysis["indirect_files"] == ["src/dashboard.ts", "src/orders.ts"]
    assert analysis["blast_radius"] == 4
    assert analysis["complete"] is True
    assert analysis["risk"] == "high"


def test_controlled_six_file_local_analysis(tmp_path: Path) -> None:
    repo = tmp_path / "controlled-repo"
    repo.mkdir()
    for rel, content in BASE_FILES.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")

    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    # Uncommitted modification to auth.ts
    (repo / "src/auth.ts").write_text(HEAD_AUTH_TS, encoding="utf-8", newline="\n")

    client = TestClient(create_app())
    response = client.post("/analyze/local", json={"repository_path": str(repo)})
    assert response.status_code == 200
    _assert_expected_six_file_graph(response.json(), "local")


def test_controlled_six_file_github_snapshot_analysis() -> None:
    head_files = {**BASE_FILES, "src/auth.ts": HEAD_AUTH_TS}
    snapshot_payload = {
        "source": "github",
        "repository": "example/controlled-shop",
        "pull_request_number": 1,
        "base_ref": "base_sha_001",
        "head_ref": "head_sha_002",
        "target_base_ref": "target_sha_000",
        "changed_files": [
            {
                "path": "src/auth.ts",
                "status": "modified",
                "previous_path": None,
                "additions": 1,
                "deletions": 1,
                "patch": None,
                "patch_available": False,
            }
        ],
        "base_files": BASE_FILES,
        "head_files": head_files,
        "metadata": {
            "total_files": len(BASE_FILES),
            "base_files_count": len(BASE_FILES),
            "head_files_count": len(head_files),
            "changed_files_count": 1,
            "snapshot_complete": True,
            "comparison_mode": "merge_base",
            "warnings": [],
            "skipped_files": [],
            "tree_truncated": False,
            "files_truncated": False,
        },
    }

    client = TestClient(create_app())
    response = client.post("/analyze/github", json=snapshot_payload)
    assert response.status_code == 200
    _assert_expected_six_file_graph(response.json(), "github")
