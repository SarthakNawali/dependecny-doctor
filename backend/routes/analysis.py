"""Run the same graph and impact pipeline for both request types."""

from backend.core.graph import serialize_graph
from backend.core.pipeline import analyze_snapshot_with_graph
from backend.models.api import AnalysisResponse, ErrorResponse, GitHubAnalysisRequest
from backend.models.repository import LocalSnapshot
from backend.utils.exceptions import AnalysisError

ERRORS = {code: {"model": ErrorResponse} for code in (404, 422, 500)}


def analyze(
    snapshot: LocalSnapshot | GitHubAnalysisRequest, focus: str | None
) -> AnalysisResponse:
    report, graph = analyze_snapshot_with_graph(snapshot)
    if focus is not None and focus not in graph:
        raise AnalysisError(
            404, "focus_not_found", "Focus file is absent from the analyzed head graph."
        )
    return AnalysisResponse(
        source=snapshot.source,
        repository=snapshot.repository,
        base_ref=snapshot.base_ref,
        head_ref=snapshot.head_ref,
        pull_request_number=snapshot.pull_request_number
        if snapshot.source == "github"
        else None,
        graph=serialize_graph(graph, focus=focus, warnings=snapshot.metadata.warnings),
        analysis=report,
    )
