"""Health check routes for the Dependency Doctor cloud backend."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from cloud.dependencies import ServiceContainer, get_services

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Sanitized service health status payload."""

    status: str
    service: str
    version: str
    github_app_configured: bool
    oauth_configured: bool


class RootResponse(BaseModel):
    """Sanitized root index response pointing to service endpoints."""

    service: str
    status: str
    docs_url: str
    health_url: str


@router.get("/", response_model=RootResponse)
async def root() -> RootResponse:
    """Provide a friendly root index pointing to Swagger UI and health checks."""
    return RootResponse(
        service="dependency-doctor-cloud",
        status="ok",
        docs_url="/docs",
        health_url="/health",
    )


@router.get("/health", response_model=HealthResponse)
async def health_check(
    services: ServiceContainer = Depends(get_services),
) -> HealthResponse:
    """Return service health status without exposing secrets or private config."""
    cfg = services.settings
    github_app_configured = bool((cfg.GITHUB_APP_ID or cfg.GITHUB_CLIENT_ID) and cfg.GITHUB_PRIVATE_KEY_PATH)
    oauth_configured = bool(cfg.GITHUB_CLIENT_ID and cfg.GITHUB_CLIENT_SECRET)
    return HealthResponse(
        status="ok",
        service="dependency-doctor-cloud",
        version="0.1.0",
        github_app_configured=github_app_configured,
        oauth_configured=oauth_configured,
    )
