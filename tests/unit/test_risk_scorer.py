import pytest

from backend.core.pipeline import analyze_files


@pytest.mark.parametrize(
    ("before", "after", "consumer", "risk"),
    [
        ("export function f(){}", "", "import {f} from './m'", "high"),
        (
            "export function f(){}",
            "export class f {}",
            "import {f} from './m'; f()",
            "high",
        ),
        ("export default function f(){}", "", "import g from './m'", "high"),
        ("export function f(){}", "", "import './m'", "medium"),
        ("export const f=1", "export const f=2", "import {f} from './m'", "medium"),
        (
            "export const f=1",
            "export const f=1; export const g=2",
            "import {f} from './m'",
            "low",
        ),
        ("", "export const f=1", "", "low"),
        ("", "const x = ;", "", "medium"),
    ],
)
def test_risk_rules(before, after, consumer, risk):
    report = analyze_files(
        {"m.ts": before, "app.ts": consumer}, {"m.ts": after, "app.ts": consumer}
    )
    assert report.risk == risk
    assert bool(any(i.evidence for i in report.impacts)) == (risk == "high")
    assert report.reason


def test_no_changes():
    result = analyze_files({}, {})
    assert result.complete and result.risk == "low"
    assert result.blast_radius == 0 and not result.changes
