"""Compare two independent source maps or a normalized Phase 1 snapshot."""

from collections.abc import Mapping
from functools import lru_cache
from typing import TYPE_CHECKING

import networkx as nx

from backend.core.analysis.change_detector import detect_symbols
from backend.core.analysis.impact_analyzer import trace_impacts
from backend.core.analysis.report_generator import generate_report
from backend.core.analysis.risk_scorer import change_risk
from backend.core.graph import build_parsed_graph
from backend.core.parser import parse_ast, parse_files
from backend.models.analysis_report import AnalysisReport, FileChange, Issue

if TYPE_CHECKING:
    from backend.models.api import GitHubAnalysisRequest
    from backend.models.repository import LocalSnapshot
    from cloud.github.models import RepositorySnapshot

    Snapshot = LocalSnapshot | RepositorySnapshot | GitHubAnalysisRequest


def analyze_files(
    base_files: Mapping[str, str],
    head_files: Mapping[str, str],
    *,
    renames: Mapping[str, str] | None = None,
    issues: list[Issue] | None = None,
) -> AnalysisReport:
    """Compare maps using optional Git rename hints keyed by new path."""
    report, _ = _compare(
        base_files, head_files, renames=renames, issues=list(issues or [])
    )
    return report


def _compare(
    base_files: Mapping[str, str],
    head_files: Mapping[str, str],
    *,
    renames: Mapping[str, str] | None,
    issues: list[Issue],
) -> tuple[AnalysisReport, nx.DiGraph]:
    """Keep the head graph used for traversal so API clients get the same nodes."""

    renames = {
        new: old
        for new, old in (renames or {}).items()
        if old in base_files
        and new in head_files
        and old not in head_files
        and new not in base_files
    }
    base = parse_files(base_files)
    head = parse_files(head_files)
    for revision, parsed in (("base", base), ("head", head)):
        for path, facts in parsed.items():
            for diagnostic in facts.diagnostics:
                issues.append(
                    Issue(
                        code=diagnostic.code,
                        path=path,
                        revision=revision,
                        line=diagnostic.line,
                        message=diagnostic.message,
                    )
                )

    @lru_cache(maxsize=64)
    def head_root(path):
        return parse_ast(path, head_files[path]).root_node

    changes = []
    for path in sorted((base_files.keys() | head_files.keys()) - set(renames.values())):
        old = renames.get(path, path)
        if path in renames:
            status = "renamed"
        elif old not in base_files:
            status = "added"
        elif path not in head_files:
            status = "removed"
        elif base_files[old] != head_files[path]:
            status = "modified"
        else:
            continue
        before = (
            (parse_ast(old, base_files[old]).root_node, base[old])
            if old in base
            else None
        )
        after = (head_root(path), head[path]) if path in head else None
        if (path in head_files and not after) or (old in base_files and not before):
            issues.append(
                Issue(
                    code="unsupported_file",
                    path=path,
                    message="Only file-level impact is available for this file type",
                )
            )
            symbols = []
        else:
            symbols = detect_symbols(before, after, issues)
        risk, reason = change_risk(status, symbols)
        changes.append(
            FileChange(
                path=path,
                previous_path=renames.get(path),
                status=status,
                symbols=symbols,
                risk=risk,
                reason=reason,
            )
        )

    head_graph = build_parsed_graph(head, paths=head_files)
    impacts = trace_impacts(
        changes,
        build_parsed_graph(base, paths=base_files),
        head_graph,
        head,
        head_root,
        issues,
    )
    return generate_report(changes, impacts, issues), head_graph


def analyze_snapshot(snapshot: "Snapshot") -> AnalysisReport:
    report, _ = analyze_snapshot_with_graph(snapshot)
    return report


def analyze_snapshot_with_graph(
    snapshot: "Snapshot",
) -> tuple[AnalysisReport, nx.DiGraph]:
    """Do not infer deletions from partial or skipped snapshot contents."""
    meta = snapshot.metadata
    issues = [
        Issue(code="snapshot_warning", message=warning) for warning in meta.warnings
    ]
    skipped = set(meta.skipped_files)
    renames = {}
    base = snapshot.base_files
    head = snapshot.head_files
    if not meta.snapshot_complete:
        issues.append(
            Issue(
                code="incomplete_snapshot",
                message="Snapshot is incomplete. Impact may be underestimated.",
            )
        )
    added, removed = set(), set()
    for item in snapshot.changed_files:
        old = item.previous_path or item.path
        if item.status == "renamed" and item.previous_path:
            renames[item.path] = old
        if item.status in ("added", "renamed"):
            added.add(item.path)
        if item.status in ("removed", "deleted", "renamed"):
            removed.add(old)
        if (item.status != "added" and old not in base) or (
            item.status not in ("removed", "deleted") and item.path not in head
        ):
            skipped.update((old, item.path))
    if not meta.snapshot_complete:
        skipped.update((base.keys() - head.keys()) - removed)
        skipped.update((head.keys() - base.keys()) - added)
    for path in sorted(skipped):
        issues.append(
            Issue(
                code="skipped_file",
                path=path,
                message="Missing or skipped source revision",
            )
        )
    return _compare(
        {p: v for p, v in base.items() if p not in skipped},
        {p: v for p, v in head.items() if p not in skipped},
        renames=renames,
        issues=issues,
    )
