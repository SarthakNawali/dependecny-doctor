import json
from pathlib import Path

import pytest

from backend.core.pipeline import analyze_files, analyze_snapshot
from backend.models.analysis_report import AnalysisReport
from cloud.github.models import (
    RepositorySnapshot,
    SnapshotChangedFile,
    SnapshotMetadata,
)


def test_demo_real_access_sites_and_deduplicated_radius():
    root = Path(__file__).resolve().parents[2] / "demo-repository"
    base = {
        p.relative_to(root).as_posix(): p.read_text()
        for folder in ("src", "tests")
        for p in (root / folder).glob("*.ts")
    }
    head = dict(base)
    head["src/auth.ts"] = head["src/auth.ts"].replace(
        "email: normalized", "address: normalized"
    )
    head["src/profile.ts"] = head["src/profile.ts"].replace(
        "user.email", "user.address"
    )
    report = analyze_files(base, head)
    assert report.complete and report.risk == "high"
    assert report.blast_radius == 5
    assert report.indirect_files == ["tests/checkout.test.ts"]
    assert [(i.path, e.line, e.field) for i in report.impacts for e in i.evidence] == [
        ("src/checkout.ts", 8, "email"),
        ("tests/auth.test.ts", 5, "email"),
    ]
    assert all(i.risk == "high" for i in report.impacts if i.evidence)
    assert AnalysisReport.model_validate_json(report.model_dump_json()) == report


def test_cycle_and_shortest_paths():
    base = {
        "a.ts": "import './b'; export const a=1",
        "b.ts": "import './a';",
        "c.ts": "import './b';",
        "d.ts": "import './a'; import './b';",
        "unrelated.ts": "",
    }
    report = analyze_files(base, {**base, "a.ts": base["a.ts"].replace("=1", "=2")})
    assert report.direct_files == ["b.ts", "d.ts"]
    assert report.indirect_files == ["c.ts"]
    assert report.blast_radius == 3
    assert report.impacts[1].chain == ["c.ts", "b.ts", "a.ts"]


@pytest.mark.parametrize(
    "consumer",
    [
        "import {user as read} from './m'; read().email",
        "import * as api from './m'; api.user()?.email",
        "import {user} from './m'; const {email: address}=user()",
        "import {user} from './m'; const v = await user(); v['email']",
        "const {user} = require('./m'); user().email",
    ],
)
def test_alias_and_destructuring_evidence(consumer):
    base = {"m.ts": "export function user(){return {email:1}}", "c.ts": consumer}
    report = analyze_files(
        base, {**base, "m.ts": "export function user(){return {address:1}}"}
    )
    assert report.risk == "high"
    assert report.impacts[0].evidence[0].field == "email"


@pytest.mark.parametrize(
    "usage",
    [
        "function unrelated(user){ return user().email }",
        "const value=user(); function test(value){return value.email}",
        "const value=user(); other.email; value.address",
        "const value=user(); { const value=other; value.email; }",
    ],
)
def test_unrelated_names_do_not_produce_breakage(usage):
    base = {
        "m.ts": "export const user=()=>({email:1})",
        "c.ts": "import {user} from './m'; " + usage,
    }
    report = analyze_files(
        base, {**base, "m.ts": "export const user=()=>({address:1})"}
    )
    assert not report.impacts[0].evidence
    assert report.risk == "medium"


@pytest.mark.parametrize(
    "consumer",
    [
        "import {old as x} from './m';",
        "export {old as x} from './m';",
        "import * as api from './m'; api.old()",
    ],
)
def test_stale_export_rename(consumer):
    base = {"m.ts": "export function old(){}", "x.ts": consumer}
    report = analyze_files(base, {**base, "m.ts": "export function replacement(){}"})
    assert report.impacts[0].evidence[0].code == "missing_export"
    assert report.changes[0].symbols[0].status == "renamed"


def test_deleted_module_retains_stale_and_transitive_consumers_only():
    base = {
        "m.ts": "export const x=1",
        "use.ts": "import './m';",
        "app.ts": "import './use';",
        "fixed.ts": "import './m';",
        "removed.ts": "import './m';",
    }
    report = analyze_files(
        base, {"use.ts": base["use.ts"], "app.ts": base["app.ts"], "fixed.ts": ""}
    )
    assert report.direct_files == ["use.ts"] and report.indirect_files == ["app.ts"]
    assert report.risk == "high"
    assert (
        next(i for i in report.impacts if i.path == "use.ts").evidence[0].code
        == "missing_module"
    )
    assert not report.complete and report.issues[0].code == "unresolved_import"


def test_git_file_rename_and_migrated_import():
    base = {
        "old.ts": "export const x=1",
        "stale.ts": "import './old';",
        "ok.ts": "import './old';",
    }
    head = {
        "new.ts": base["old.ts"],
        "stale.ts": base["stale.ts"],
        "ok.ts": "import './new';",
    }
    report = analyze_files(base, head, renames={"new.ts": "old.ts"})
    assert report.changes[0].previous_path == "old.ts"
    assert [i.path for i in report.impacts if i.evidence] == ["stale.ts"]


def test_truncated_github_snapshot_does_not_invent_deletions():
    snapshot = RepositorySnapshot(
        repository="a/b",
        pull_request_number=5,
        base_ref="a",
        head_ref="b",
        target_base_ref="a",
        base_files={"a.ts": "export const x=1", "b.ts": "import './a'"},
        head_files={"b.ts": "import './a'"},
        changed_files=[SnapshotChangedFile(path="a.ts", status="modified")],
        metadata=SnapshotMetadata(
            total_files=2,
            base_files_count=2,
            head_files_count=1,
            changed_files_count=1,
            snapshot_complete=False,
            warnings=["Truncated tree"],
        ),
    )
    report = analyze_snapshot(snapshot)
    assert not report.complete and not report.changes
    assert {"snapshot_warning", "skipped_file", "incomplete_snapshot"} <= {
        i.code for i in report.issues
    }


def test_deterministic_json_and_unsupported_input():
    base = {"b.ts": "import(name);", "a.json": "{}"}
    head = {**base, "a.json": '{"x":1}'}
    result = analyze_files(base, head)
    assert not result.complete
    assert {i.code for i in result.issues} == {"dynamic_import", "unsupported_file"}
    assert (
        json.loads(result.model_dump_json())
        == analyze_files(dict(reversed(list(base.items()))), head).model_dump()
    )


@pytest.mark.parametrize(
    ("usage", "code"),
    [
        ("export * from './m';", "indirect_export"),
        ("import {f} from './m'; f()[key]", "computed_access"),
        ("import {f} from './m'; let value=f(); value.x", "unsupported_binding"),
        ("import {f} from './m'; f().x; const invalid = ;", "syntax_error"),
    ],
)
def test_incomplete_consumer_analysis_is_explicit(usage, code):
    base = {"m.ts": "export function f(){return {x:1}}", "c.ts": usage}
    report = analyze_files(base, {**base, "m.ts": "export function f(){return {y:1}}"})
    assert not report.complete and report.risk == "medium"
    assert code in {issue.code for issue in report.issues}
    assert not report.impacts[0].evidence


def test_shared_report_contract():
    root = Path(__file__).resolve().parents[2]
    schema = json.loads((root / "shared/schemas/analysis-report.json").read_text())
    assert schema == AnalysisReport.model_json_schema(mode="serialization")
    payload = (root / "shared/examples/analysis-report.json").read_text()
    example = AnalysisReport.model_validate_json(payload)
    assert example.risk == "high" and example.blast_radius == 2
