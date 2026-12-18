"""Trace current consumers, restoring only demonstrably stale module links."""

from collections.abc import Callable, Mapping

import networkx as nx
from tree_sitter import Node

from backend.core.analysis.breaking_changes import consumer_evidence
from backend.core.analysis.risk_scorer import impact_risk
from backend.models.analysis_report import Evidence, FileChange, Impact, Issue
from backend.models.dependency import ParsedFile


def trace_impacts(
    changes: list[FileChange],
    base: nx.DiGraph,
    head: nx.DiGraph,
    facts: Mapping[str, ParsedFile],
    get_root: Callable[[str], Node],
    issues: list[Issue],
) -> list[Impact]:
    reverse = head.reverse(copy=False)
    impacts = []
    moved = {
        change.previous_path: change.path for change in changes if change.previous_path
    }
    for change in changes:
        old_path = change.previous_path or change.path
        stale = {}
        if change.status in ("removed", "renamed") and old_path in base:
            # An unresolved specifier must have resolved to this exact file in base.
            for old_consumer in base.predecessors(old_path):
                path = moved.get(old_consumer, old_consumer)
                parsed = facts.get(path)
                if not parsed or any(
                    d.code == "syntax_error" for d in parsed.diagnostics
                ):
                    continue
                sources = {i.source for i in base[old_consumer][old_path]["imports"]}
                for site in parsed.imports:
                    if site.resolution == "unresolved" and site.source in sources:
                        stale.setdefault(path, []).append(
                            Evidence(
                                code="missing_module",
                                line=site.line,
                                message=f"{site.source} previously resolved to {old_path}, which is {change.status}",
                            )
                        )
        if stale:
            search = reverse.copy()
            search.add_edges_from((change.path, path) for path in stale)
        else:
            search = reverse
        if change.path not in search:
            continue
        modified = any(s.status == "modified" for s in change.symbols)
        check_consumers = any(
            s.exported
            and (
                s.status in ("removed", "renamed")
                or s.removed_fields
                or s.previous_kind == "function"
            )
            for s in change.symbols
        )
        chains = nx.single_source_shortest_path(search, change.path)
        for path in sorted(chains):
            if path == change.path:
                continue
            chain = chains[path][::-1]
            direct = len(chain) == 2
            evidence = stale.get(path, [])
            if direct and head.has_edge(path, change.path) and check_consumers:
                evidence.extend(
                    consumer_evidence(
                        change,
                        head[path][change.path]["imports"],
                        facts[path],
                        get_root(path),
                        issues,
                    )
                )
            risk, reason = impact_risk(change.risk, direct, bool(evidence), modified)
            impacts.append(
                Impact(
                    path=path,
                    source=change.path,
                    chain=chain,
                    relation="direct" if direct else "indirect",
                    evidence=evidence,
                    risk=risk,
                    reason=reason,
                )
            )
    return impacts
