"""FastAPI routes for GitHub installations and repositories."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from cloud.auth.sessions import UserSession
from cloud.dependencies import ServiceContainer, get_authenticated_user_session, get_services
from cloud.github.models import BranchInfo, InstallationInfo, RepositoryInfo

router = APIRouter(prefix="/github", tags=["repositories"])


class InstallationsListResponse(BaseModel):
    """Response payload for accessible GitHub App installations."""

    installations: list[InstallationInfo] = Field(default_factory=list)
    count: int
    warnings: list[str] = Field(default_factory=list)


class RepositoriesListResponse(BaseModel):
    """Response payload for accessible GitHub repositories."""

    repositories: list[RepositoryInfo] = Field(default_factory=list)
    count: int
    warnings: list[str] = Field(default_factory=list)


class BranchesListResponse(BaseModel):
    """Response payload for repository branches."""

    branches: list[BranchInfo] = Field(default_factory=list)
    count: int
    warnings: list[str] = Field(default_factory=list)


@router.get("/installations", response_model=InstallationsListResponse)
async def list_installations(
    auth: tuple[UserSession, str] = Depends(get_authenticated_user_session),
    services: ServiceContainer = Depends(get_services),
) -> InstallationsListResponse:
    """List GitHub App installations accessible to the authenticated user."""
    _, user_token = auth
    installations, warnings = await services.installation_service.list_user_installations(user_token)
    return InstallationsListResponse(
        installations=installations,
        count=len(installations),
        warnings=warnings,
    )


@router.get("/repositories", response_model=RepositoriesListResponse)
async def list_repositories(
    installation_id: int | None = Query(default=None, gt=0),
    auth: tuple[UserSession, str] = Depends(get_authenticated_user_session),
    services: ServiceContainer = Depends(get_services),
) -> RepositoriesListResponse:
    """List repositories accessible to the authenticated user (optionally scoped by installation)."""
    _, user_token = auth
    repos, warnings = await services.repository_service.list_repositories(
        user_token=user_token,
        installation_id=installation_id,
    )
    return RepositoriesListResponse(
        repositories=repos,
        count=len(repos),
        warnings=warnings,
    )


@router.get("/repositories/{owner}/{repo}", response_model=RepositoryInfo)
async def get_repository(
    owner: str,
    repo: str,
    installation_id: int | None = Query(default=None, gt=0),
    session_id_auth: tuple[UserSession, str] = Depends(get_authenticated_user_session),
    services: ServiceContainer = Depends(get_services),
) -> RepositoryInfo:
    """Retrieve normalized metadata for an authorized repository."""
    session, _ = session_id_auth
    _, _, repository = await services.permission_service.authorize_repository(
        session.session_id,
        owner,
        repo,
        installation_id=installation_id,
    )
    return repository


@router.get("/repositories/{owner}/{repo}/branches", response_model=BranchesListResponse)
async def list_repository_branches(
    owner: str,
    repo: str,
    installation_id: int | None = Query(default=None, gt=0),
    auth: tuple[UserSession, str] = Depends(get_authenticated_user_session),
    services: ServiceContainer = Depends(get_services),
) -> BranchesListResponse:
    """List branches for an authorized repository."""
    _, user_token = auth
    branches, warnings = await services.repository_service.list_branches(
        owner,
        repo,
        user_token=user_token,
        installation_id=installation_id,
    )
    return BranchesListResponse(
        branches=branches,
        count=len(branches),
        warnings=warnings,
    )
