"""Explicit AI requests only. The regular analysis routes always stay offline."""

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool

from backend.models.api import (
    FilePath,
    GitHubAnalysisRequest,
    LocalAnalysisRequest,
)
from backend.routes.github import analyze_github
from backend.routes.local import analyze_local, require_loopback
from cloud.agents.doctor_agent import diagnose
from cloud.agents.response_validator import DiagnosisResponse

router = APIRouter(tags=["agent"])


@router.post("/agent/diagnose")
async def diagnose_snapshot(
    payload: LocalAnalysisRequest | GitHubAnalysisRequest,
    request: Request,
    response: Response,
    focus: FilePath | None = None,
) -> DiagnosisResponse:
    """Return the complete static result with best-effort Bedrock advice."""
    require_loopback(request)
    response.headers["Cache-Control"] = "no-store"
    analyze = (
        analyze_local if isinstance(payload, LocalAnalysisRequest) else analyze_github
    )
    result = await run_in_threadpool(analyze, payload, request, focus)
    ai = await diagnose(result.analysis, request.app.state.settings)
    return DiagnosisResponse(**dict(result), ai=ai)
