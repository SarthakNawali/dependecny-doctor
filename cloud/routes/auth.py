"""GitHub user authentication, OAuth callback, and installation setup routes."""

from __future__ import annotations

from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from cloud.auth.permissions import SESSION_COOKIE_NAME
from cloud.auth.sessions import PublicSessionInfo, UserSession
from cloud.dependencies import (
    ServiceContainer,
    get_authenticated_user_session,
    get_services,
    get_session_id,
)
from cloud.github.models import GitHubUserInfo

router = APIRouter(prefix="/auth", tags=["authentication"])


class AuthStartResponse(BaseModel):
    """Response containing the GitHub OAuth authorization URL and state."""

    authorization_url: str
    state: str


class SetupUrlResponse(BaseModel):
    """Response containing the GitHub App installation URL."""

    installation_url: str


class ExtensionCallbackResponse(BaseModel):
    """Callback payload for VS Code extension login when no redirect URI is used."""

    authenticated: bool
    user: GitHubUserInfo
    handoff_code: str
    expires_at: str


class ExtensionExchangeRequest(BaseModel):
    """Request body for exchanging a single-use VS Code handoff code."""

    code: str = Field(min_length=1)
    code_verifier: str | None = None


class ExtensionExchangeResponse(BaseModel):
    """Application session response returned to the VS Code extension."""

    session_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: str
    user: GitHubUserInfo


class LogoutResponse(BaseModel):
    """Response payload for session logout."""

    authenticated: bool = False
    logged_out: bool = True


@router.get("/github", response_model=AuthStartResponse)
async def github_login(
    client: Literal["web", "vscode"] = Query(default="web"),
    redirect_uri: str | None = Query(default=None),
    code_challenge: str | None = Query(default=None),
    redirect: bool = Query(default=False),
    services: ServiceContainer = Depends(get_services),
) -> AuthStartResponse | RedirectResponse:
    """Initiate GitHub App user authorization."""
    auth_url, state = services.oauth_service.create_authorization_url(
        client_type=client,
        redirect_uri=redirect_uri,
        code_challenge=code_challenge,
    )
    if redirect:
        return RedirectResponse(url=auth_url, status_code=302)
    return AuthStartResponse(authorization_url=auth_url, state=state)


@router.get(
    "/github/callback",
    response_model=None,
    responses={200: {"model": PublicSessionInfo}},
)
async def github_callback(
    response: Response,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    error_description: str | None = Query(default=None),
    services: ServiceContainer = Depends(get_services),
) -> PublicSessionInfo | ExtensionCallbackResponse | RedirectResponse:
    """Handle the GitHub OAuth callback and establish a server-side session."""
    result = await services.oauth_service.handle_callback(
        code=code,
        state=state,
        error=error,
        error_description=error_description,
    )

    if result.client_type == "vscode" and result.handoff_code:
        if result.redirect_uri:
            separator = "&" if "?" in result.redirect_uri else "?"
            target = f"{result.redirect_uri}{separator}{urlencode({'code': result.handoff_code})}"
            return RedirectResponse(url=target, status_code=302)
        return ExtensionCallbackResponse(
            authenticated=True,
            user=result.session.user,
            handoff_code=result.handoff_code,
            expires_at=result.session.expires_at.isoformat(),
        )

    is_https = services.settings.GITHUB_CALLBACK_URL.startswith("https://")
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=result.session.session_id,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=services.settings.SESSION_EXPIRY_MINUTES * 60,
        path="/",
    )
    return result.public_session


@router.post("/extension/exchange", response_model=ExtensionExchangeResponse)
async def exchange_extension_handoff(
    payload: ExtensionExchangeRequest,
    services: ServiceContainer = Depends(get_services),
) -> ExtensionExchangeResponse:
    """Exchange a single-use handoff code for an application bearer session token."""
    session = services.session_manager.exchange_handoff_code(
        payload.code,
        code_verifier=payload.code_verifier,
    )
    return ExtensionExchangeResponse(
        session_token=session.session_id,
        expires_at=session.expires_at.isoformat(),
        user=session.user,
    )


@router.get("/github/setup", response_model=SetupUrlResponse)
async def github_app_setup(
    state: str | None = Query(default=None),
    redirect: bool = Query(default=False),
    services: ServiceContainer = Depends(get_services),
) -> SetupUrlResponse | RedirectResponse:
    """Return or redirect to the GitHub App installation setup page."""
    install_url = services.oauth_service.create_installation_setup_url(state=state)
    if redirect:
        return RedirectResponse(url=install_url, status_code=302)
    return SetupUrlResponse(installation_url=install_url)


@router.get("/me", response_model=PublicSessionInfo)
async def auth_me(
    auth: tuple[UserSession, str] = Depends(get_authenticated_user_session),
) -> PublicSessionInfo:
    """Return the currently authenticated user's sanitized session info."""
    session, _ = auth
    return session.to_public()


@router.post("/logout", response_model=LogoutResponse)
async def auth_logout(
    response: Response,
    session_id: str | None = Depends(get_session_id),
    services: ServiceContainer = Depends(get_services),
) -> LogoutResponse:
    """Revoke the active application session and clear the session cookie."""
    services.session_manager.revoke_session(session_id)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return LogoutResponse(authenticated=False, logged_out=True)
