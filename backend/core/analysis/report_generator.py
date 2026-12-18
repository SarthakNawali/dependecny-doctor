from backend.core.analysis.risk_scorer import overall_risk
from backend.models.analysis_report import AnalysisReport, FileChange, Impact, Issue


def generate_report(
    changes: list[FileChange], impacts: list[Impact], issues: list[Issue]
) -> AnalysisReport:
    direct = {item.path for item in impacts if item.relation == "direct"}
    indirect = {item.path for item in impacts} - direct
    risk, reason = overall_risk(changes, impacts, issues)
    return AnalysisReport(
        changes=changes,
        impacts=impacts,
        risk=risk,
        reason=reason,
        direct_files=sorted(direct),
        indirect_files=sorted(indirect),
        blast_radius=len(direct) + len(indirect),
        complete=not issues,
        issues=list({issue.model_dump_json(): issue for issue in issues}.values()),
    )
