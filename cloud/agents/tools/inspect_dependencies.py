from backend.models.analysis_report import AnalysisReport
from cloud.agents.evidence import Case


def inspect_dependencies(case: Case, report: AnalysisReport) -> dict:
    """Trace affected consumers back to the changed file, including indirect paths."""
    impacts = [i for i in report.impacts if i.source == case.change.path]
    return {
        "consumer_count": len(impacts),
        "chains": [i.chain[:10] for i in impacts[:8]],
        "site_chain": case.impact.chain if case.impact else [],
    }
