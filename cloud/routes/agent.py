"""Authenticate and analyze the PR through the existing GitHub service."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from backend.models.api import AnalysisResponse
from cloud.agents.doctor_agent import diagnose
from cloud.agents.response_validator import DiagnosisResponse
from cloud.auth.sessions import UserSession
from cloud.dependencies import (
    ServiceContainer,
    get_authenticated_user_session,
    get_services,
)
from cloud.github.models import AnalyzePullRequestRequest
from cloud.routes.pull_requests import analyze_github_pull_request

router = APIRouter(tags=["agent"])


@router.post("/agent/diagnose")
async def diagnose_pull_request(
    payload: AnalyzePullRequestRequest,
    response: Response,
    auth: Annotated[tuple[UserSession, str], Depends(get_authenticated_user_session)],
    services: Annotated[ServiceContainer, Depends(get_services)],
) -> DiagnosisResponse:
    """Run authenticated GitHub analysis and optionally request a diagnosis."""
    data = await analyze_github_pull_request(payload, response, auth, services)
    result = AnalysisResponse.model_validate(data)
    ai = await diagnose(result.analysis, services.settings)
    return DiagnosisResponse(**dict(result), ai=ai)
