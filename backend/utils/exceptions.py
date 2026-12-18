"""API error responses exclude raw request bodies, Git output and tracebacks."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from backend.models.api import ErrorResponse


class AnalysisError(Exception):
    def __init__(self, status: int, code: str, detail: str):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def error(status: int, code: str, detail: str) -> JSONResponse:
    body = ErrorResponse(error=code, detail=detail)
    return JSONResponse(content=body.model_dump(), status_code=status)


def register_handlers(app: FastAPI) -> None:
    @app.exception_handler(AnalysisError)
    async def analysis_error(_: Request, exc: AnalysisError):
        return error(exc.status, exc.code, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # Validation errors can contain complete source maps and user-controlled keys.
        first = exc.errors()[0]
        if first["type"] == "json_invalid":
            return error(422, "invalid_request", "Malformed JSON body.")
        location = first["loc"]
        field = location[1] if len(location) > 1 else "body"
        if first["type"] == "extra_forbidden":
            return error(422, "invalid_request", "Unexpected request field.")
        return error(422, "invalid_request", f"Invalid {field}. {first['msg']}")

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        response = error(exc.status_code, "http_error", str(exc.detail))
        response.headers.update(exc.headers or {})
        return response

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, exc: Exception):
        return error(500, "internal_error", "Analysis failed unexpectedly.")
