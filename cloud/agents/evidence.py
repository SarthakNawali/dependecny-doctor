"""Index concrete consumer sites first, then uncovered changes for review."""

from dataclasses import dataclass

from backend.models.analysis_report import (
    AnalysisReport,
    Evidence,
    FileChange,
    Impact,
    SymbolChange,
)

MAX_CASES = 12


@dataclass(frozen=True)
class Case:
    change: FileChange
    symbol: SymbolChange | None
    impact: Impact | None = None
    evidence: Evidence | None = None

    def reference(self) -> dict:
        site, symbol = self.evidence, self.symbol
        return {
            "source": self.change.path,
            "path": self.impact.path if self.impact else self.change.path,
            "line": site.line if site else symbol.head_line if symbol else None,
            "code": site.code if site else "review",
            "symbol": site.symbol if site else symbol.name if symbol else None,
            "field": site.field if site else None,
        }


def index_cases(report: AnalysisReport) -> dict[int, Case]:
    changes = {change.path: change for change in report.changes}
    covered = set()
    cases = {}
    for impact in report.impacts:
        for site in impact.evidence:
            change = changes[impact.source]
            symbol = next(
                (
                    s
                    for s in change.symbols
                    if s.exported and (s.previous_name or s.name) == site.symbol
                ),
                None,
            )
            covered.add(change.path)
            cases[len(cases) + 1] = Case(change, symbol, impact, site)
            if len(cases) == MAX_CASES:
                return cases

    for change in sorted(changes.values(), key=lambda c: c.risk == "low"):
        if change.path in covered:
            continue
        for symbol in change.symbols or [None]:
            cases[len(cases) + 1] = Case(change, symbol)
            if len(cases) == MAX_CASES:
                return cases
    return cases
