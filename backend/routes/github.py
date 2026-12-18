from fastapi import APIRouter, Request

from backend.models.api import (
    AnalysisResponse,
    ErrorResponse,
    FilePath,
    GitHubAnalysisRequest,
)
from backend.routes.analysis import ERRORS, analyze
from backend.utils.exceptions import AnalysisError

router = APIRouter(tags=["analysis"])


@router.post("/analyze/github", responses={**ERRORS, 413: {"model": ErrorResponse}})
def analyze_github(
    payload: GitHubAnalysisRequest, request: Request, focus: FilePath | None = None
) -> AnalysisResponse:
    """Analyze the JSON returned by POST /github/snapshot without a network call."""
    settings = request.app.state.settings
    for files in (payload.base_files, payload.head_files):
        if len(files) > settings.SNAPSHOT_MAX_FILES or any(
            len(code.encode("utf-8")) > settings.SNAPSHOT_MAX_FILE_KB * 1024
            for code in files.values()
        ):
            raise AnalysisError(
                413,
                "snapshot_too_large",
                f"Limit each revision to {settings.SNAPSHOT_MAX_FILES} files and each source file to {settings.SNAPSHOT_MAX_FILE_KB} KiB.",
            )
    return analyze(payload, focus)
