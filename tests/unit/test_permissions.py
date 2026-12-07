"""Unit tests for user OAuth state, sessions, PKCE handoff, and permission checks."""

from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from cloud.auth.callback import GitHubOAuthService, OAuthError
from cloud.auth.permissions import PermissionService
from cloud.auth.sessions import (
    HandoffExchangeError,
    SessionExpiredError,
    SessionManager,
    SessionNotFoundError,
)
from cloud.config import Settings
from cloud.github.github_api import GitHubAPIClient
from cloud.github.installation import InstallationService
from cloud.github.models import GitHubUserInfo
from cloud.github.repositories import RepositoryService


@pytest.mark.asyncio
async def test_oauth_state_replay_csrf_and_denied_authorization(test_settings: Settings) -> None:
    def api_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/user":
            return httpx.Response(200, json={"id": 1, "login": "octocat", "name": "Octo"})
        return httpx.Response(404)

    def oauth_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            return httpx.Response(
                200,
                json={"access_token": "ghu_user_token", "token_type": "bearer"},
            )
        return httpx.Response(404)

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(api_handler)
    ) as api_client:
        sessions = SessionManager(session_expiry_minutes=60)
        oauth = GitHubOAuthService(
            settings=test_settings,
            api_client=api_client,
            session_manager=sessions,
            oauth_transport=httpx.MockTransport(oauth_handler),
        )
        try:
            auth_url, state = oauth.create_authorization_url(client_type="web")
            assert "https://github.com/login/oauth/authorize" in auth_url
            assert f"state={state}" in auth_url

            # Invalid state rejected (CSRF)
            with pytest.raises(OAuthError, match="Invalid"):
                await oauth.handle_callback(code="abc", state="wrong-state")

            # Valid callback succeeds
            result = await oauth.handle_callback(code="valid-code", state=state)
            assert result.session.user.login == "octocat"
            assert result.public_session.authenticated is True

            # Replaying same state rejected
            with pytest.raises(OAuthError, match="Invalid or already consumed"):
                await oauth.handle_callback(code="valid-code", state=state)

            # Denied authorization handled cleanly
            _, denied_state = oauth.create_authorization_url(client_type="web")
            with pytest.raises(OAuthError, match="User denied"):
                await oauth.handle_callback(
                    code=None,
                    state=denied_state,
                    error="access_denied",
                    error_description="User denied access",
                )
        finally:
            await oauth.close()


@pytest.mark.asyncio
async def test_session_expiration_and_pkce_extension_handoff(test_settings: Settings) -> None:
    sessions = SessionManager(session_expiry_minutes=30)
    user = GitHubUserInfo(id=7, login="devuser")
    session = sessions.create_session(user=user, access_token="ghu_secret")

    verifier = "super-secret-pkce-verifier-string-12345"
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("utf-8")).digest()
    ).decode("ascii").rstrip("=")

    code = sessions.create_handoff_code(session.session_id, code_challenge=challenge)

    # Wrong verifier fails AND consumes single-use code
    with pytest.raises(HandoffExchangeError, match="Invalid code_verifier"):
        sessions.exchange_handoff_code(code, code_verifier="wrong-verifier")
    with pytest.raises(HandoffExchangeError, match="already used"):
        sessions.exchange_handoff_code(code, code_verifier=verifier)

    # Valid verifier succeeds once
    code2 = sessions.create_handoff_code(session.session_id, code_challenge=challenge)
    exchanged = sessions.exchange_handoff_code(code2, code_verifier=verifier)
    assert exchanged.session_id == session.session_id

    # Expired session raises SessionExpiredError
    session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    with pytest.raises(SessionExpiredError):
        sessions.require_session(session.session_id)

    with pytest.raises(SessionNotFoundError):
        sessions.require_session(None)


@pytest.mark.asyncio
async def test_permission_service_refreshes_expiring_user_token(test_settings: Settings) -> None:
    def api_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/user/installations":
            assert request.headers["Authorization"] == "Bearer ghu_refreshed"
            return httpx.Response(
                200,
                json={
                    "installations": [
                        {
                            "id": 100,
                            "target_type": "User",
                            "repository_selection": "all",
                            "account": {"id": 1, "login": "octo", "type": "User"},
                        }
                    ]
                },
            )
        return httpx.Response(404)

    def oauth_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "access_token": "ghu_refreshed",
                "refresh_token": "ghr_new",
                "expires_in": 28800,
            },
        )

    async with GitHubAPIClient(
        settings=test_settings, transport=httpx.MockTransport(api_handler)
    ) as api_client:
        sessions = SessionManager(session_expiry_minutes=60)
        oauth = GitHubOAuthService(
            settings=test_settings,
            api_client=api_client,
            session_manager=sessions,
            oauth_transport=httpx.MockTransport(oauth_handler),
        )
        inst_svc = InstallationService(api_client=api_client)
        repo_svc = RepositoryService(api_client=api_client, installation_service=inst_svc)
        perms = PermissionService(
            session_manager=sessions,
            oauth_service=oauth,
            installation_service=inst_svc,
            repository_service=repo_svc,
        )

        try:
            sess = sessions.create_session(
                user=GitHubUserInfo(id=1, login="octo"),
                access_token="ghu_expired",
                refresh_token="ghr_old",
                token_expires_in=10,  # Inside 60s refresh window
            )
            _, fresh_token, installation = await perms.authorize_installation(sess.session_id, 100)
            assert fresh_token == "ghu_refreshed"
            assert installation.id == 100
        finally:
            await oauth.close()
