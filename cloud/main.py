"""FastAPI application entrypoint for the Dependency Doctor cloud backend."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from cloud.auth.callback import OAuthError
from cloud.auth.sessions import SessionError
from cloud.config import ConfigurationError, Settings, get_settings
from cloud.dependencies import ServiceContainer
from cloud.github.exceptions import (
    GitHubAuthenticationError,
    GitHubBadRequestError,
    GitHubError,
    GitHubInstallationError,
    GitHubNetworkError,
    GitHubNotFoundError,
    GitHubPermissionError,
    GitHubRateLimitError,
    GitHubServerError,
    GitHubTimeoutError,
    GitHubValidationError,
    PullRequestConsistencyError,
)
from cloud.github.repository_fetcher import RepositorySizeLimitError
from cloud.github.snapshot_validator import SnapshotValidationError
from cloud.routes import (
    auth_router,
    health_router,
    pull_requests_router,
    repositories_router,
)
from cloud.routes.agent import router as agent_router
from cloud.services.analysis_adapter import CoreEngineError
from cloud.utils.logger import configure_logging, get_logger
from cloud.utils.security import redact_secrets

logger = get_logger(__name__)


def _error_response(
    status_code: int,
    error_code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": error_code, "detail": redact_secrets(message)},
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers that sanitize error responses."""

    @app.exception_handler(ConfigurationError)
    async def _config_error_handler(_: Request, exc: ConfigurationError) -> JSONResponse:
        return _error_response(503, "configuration_error", str(exc))

    @app.exception_handler(SessionError)
    async def _session_error_handler(_: Request, exc: SessionError) -> JSONResponse:
        return _error_response(exc.status_code, "authentication_error", exc.message)

    @app.exception_handler(OAuthError)
    async def _oauth_error_handler(_: Request, exc: OAuthError) -> JSONResponse:
        return _error_response(exc.status_code, exc.error_code or "oauth_error", exc.message)

    @app.exception_handler(RepositorySizeLimitError)
    async def _repo_size_handler(_: Request, exc: RepositorySizeLimitError) -> JSONResponse:
        return _error_response(413, "repository_too_large", exc.message)

    @app.exception_handler(GitHubRateLimitError)
    async def _rate_limit_handler(_: Request, exc: GitHubRateLimitError) -> JSONResponse:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
        return _error_response(429, "github_rate_limit", exc.message, headers=headers)

    @app.exception_handler(GitHubAuthenticationError)
    async def _gh_auth_handler(_: Request, exc: GitHubAuthenticationError) -> JSONResponse:
        return _error_response(401, "github_authentication_error", exc.message)

    @app.exception_handler(GitHubPermissionError)
    async def _gh_perm_handler(_: Request, exc: GitHubPermissionError) -> JSONResponse:
        return _error_response(403, "github_permission_denied", exc.message)

    @app.exception_handler(GitHubInstallationError)
    async def _gh_install_handler(_: Request, exc: GitHubInstallationError) -> JSONResponse:
        return _error_response(exc.status_code or 403, "github_installation_error", exc.message)

    @app.exception_handler(GitHubNotFoundError)
    async def _gh_not_found_handler(_: Request, exc: GitHubNotFoundError) -> JSONResponse:
        return _error_response(404, "github_not_found", exc.message)

    @app.exception_handler(GitHubBadRequestError)
    async def _gh_bad_req_handler(_: Request, exc: GitHubBadRequestError) -> JSONResponse:
        return _error_response(400, "github_bad_request", exc.message)

    @app.exception_handler(GitHubValidationError)
    async def _gh_validation_handler(_: Request, exc: GitHubValidationError) -> JSONResponse:
        return _error_response(422, "github_validation_error", exc.message)

    @app.exception_handler(SnapshotValidationError)
    async def _snapshot_validation_handler(_: Request, exc: SnapshotValidationError) -> JSONResponse:
        return _error_response(422, "snapshot_validation_error", exc.message)

    @app.exception_handler(CoreEngineError)
    async def _core_engine_handler(_: Request, exc: CoreEngineError) -> JSONResponse:
        return _error_response(exc.status_code or 502, "core_engine_error", exc.message)

    @app.exception_handler(PullRequestConsistencyError)
    async def _pr_consistency_handler(_: Request, exc: PullRequestConsistencyError) -> JSONResponse:
        return _error_response(409, "pull_request_consistency_error", exc.message)

    @app.exception_handler(GitHubTimeoutError)
    async def _gh_timeout_handler(_: Request, exc: GitHubTimeoutError) -> JSONResponse:
        return _error_response(504, "github_timeout", exc.message)

    @app.exception_handler(GitHubNetworkError)
    async def _gh_network_handler(_: Request, exc: GitHubNetworkError) -> JSONResponse:
        return _error_response(502, "github_network_error", exc.message)

    @app.exception_handler(GitHubServerError)
    async def _gh_server_handler(_: Request, exc: GitHubServerError) -> JSONResponse:
        return _error_response(502, "github_upstream_error", exc.message)

    @app.exception_handler(GitHubError)
    async def _gh_generic_handler(_: Request, exc: GitHubError) -> JSONResponse:
        return _error_response(exc.status_code or 502, "github_error", exc.message)

    @app.exception_handler(ValueError)
    async def _value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
        return _error_response(400, "invalid_request", str(exc))

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled exception in cloud backend: %s", type(exc).__name__)
        return _error_response(500, "internal_server_error", "An unexpected internal error occurred.")


def create_app(
    *,
    settings: Settings | None = None,
    services: ServiceContainer | None = None,
) -> FastAPI:
    """Create and configure the Dependency Doctor Cloud FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(cfg.LOG_LEVEL)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
        container = services or ServiceContainer.create(settings=cfg)
        application.state.services = container
        if cfg.APP_ENV.lower() == "production" and not (
            cfg.SESSION_SECRET and cfg.SESSION_SECRET.get_secret_value()
        ):
            logger.warning(
                "APP_ENV=production without SESSION_SECRET configured; generating an ephemeral process secret."
            )
        logger.info(
            "Dependency Doctor Cloud Backend starting (env=%s) on %s:%s",
            cfg.APP_ENV,
            cfg.CLOUD_API_HOST,
            cfg.CLOUD_API_PORT,
        )
        try:
            yield
        finally:
            await container.close()
            logger.info("Dependency Doctor Cloud Backend shut down cleanly.")

    application = FastAPI(
        title="Dependency Doctor Cloud API",
        description=(
            "GitHub integration, authentication, repository retrieval, and pull request "
            "source snapshot backend for Dependency Doctor."
        ),
        version="0.1.0",
        docs_url="/docs" if cfg.ENABLE_DOCS else None,
        redoc_url="/redoc" if cfg.ENABLE_DOCS else None,
        lifespan=lifespan,
    )
    if services is not None:
        application.state.services = services

    allowed_origins = cfg.get_cors_allowed_origins()
    if allowed_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(repositories_router)
    application.include_router(pull_requests_router)
    application.include_router(agent_router)

    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    _cfg = get_settings()
    uvicorn.run(
        "cloud.main:app",
        host=_cfg.CLOUD_API_HOST,
        port=_cfg.CLOUD_API_PORT,
        reload=_cfg.APP_ENV.lower() != "production",
    )
