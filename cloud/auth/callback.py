"""GitHub App user OAuth authorization, state validation, and callback handling."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx

from cloud.auth.sessions import PublicSessionInfo, SessionError, SessionManager, UserSession
from cloud.config import Settings, get_settings
from cloud.github.exceptions import GitHubAuthenticationError
from cloud.github.github_api import GitHubAPIClient
from cloud.github.models import GitHubUserInfo
from cloud.utils.logger import get_logger
from cloud.utils.security import validate_github_url

logger = get_logger(__name__)

_DEFAULT_STATE_TTL_SECONDS = 600
_ALLOWED_CLIENT_TYPES = frozenset({"web", "vscode"})
_ALLOWED_EXTENSION_SCHEMES = frozenset({"vscode", "vscode-insiders"})


class OAuthError(Exception):
    """Raised when GitHub user OAuth flow fails or is denied."""

    def __init__(self, message: str, *, status_code: int = 400, error_code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


@dataclass(slots=True)
class _OAuthStateRecord:
    state: str
    created_at: datetime
    expires_at: datetime
    client_type: str
    redirect_uri: str | None = None
    code_challenge: str | None = None


@dataclass(slots=True)
class CallbackResult:
    """Normalized result of processing the GitHub OAuth callback."""

    session: UserSession
    public_session: PublicSessionInfo
    client_type: str
    handoff_code: str | None = None
    redirect_uri: str | None = None


def validate_extension_redirect_uri(redirect_uri: str | None) -> str | None:
    """Validate an optional redirect URI for VS Code extension login handoff."""
    if not redirect_uri:
        return None
    parsed = urlparse(redirect_uri.strip())
    scheme = parsed.scheme.lower()
    if scheme in _ALLOWED_EXTENSION_SCHEMES and parsed.netloc:
        return redirect_uri.strip()
    if scheme in {"http", "https"} and parsed.hostname in {"127.0.0.1", "localhost"}:
        return redirect_uri.strip()
    raise OAuthError(
        "Unsupported redirect_uri for extension handoff; expected vscode:// or localhost URI.",
        status_code=400,
    )


class GitHubOAuthService:
    """Manages GitHub App user authorization, OAuth state, and token exchange."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        api_client: GitHubAPIClient,
        session_manager: SessionManager,
        oauth_transport: httpx.AsyncBaseTransport | None = None,
        state_ttl_seconds: int = _DEFAULT_STATE_TTL_SECONDS,
    ) -> None:
        self._settings = settings or get_settings()
        self._api_client = api_client
        self._session_manager = session_manager
        self._oauth_transport = oauth_transport
        self._state_ttl = timedelta(seconds=max(60, state_ttl_seconds))
        self._pending_states: dict[str, _OAuthStateRecord] = {}
        self._oauth_client: httpx.AsyncClient | None = None

    async def _get_oauth_client(self) -> httpx.AsyncClient:
        if self._oauth_client is None or self._oauth_client.is_closed:
            self._oauth_client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._settings.GITHUB_REQUEST_TIMEOUT),
                follow_redirects=False,
                transport=self._oauth_transport,
            )
        return self._oauth_client

    async def close(self) -> None:
        """Close the internal OAuth HTTPX client."""
        if self._oauth_client is not None and not self._oauth_client.is_closed:
            await self._oauth_client.aclose()
        self._oauth_client = None

    def create_authorization_url(
        self,
        *,
        client_type: str = "web",
        redirect_uri: str | None = None,
        code_challenge: str | None = None,
    ) -> tuple[str, str]:
        """Generate a GitHub OAuth authorization URL and single-use anti-CSRF state."""
        if not self._settings.GITHUB_CLIENT_ID:
            raise OAuthError(
                "GITHUB_CLIENT_ID is not configured on the server.",
                status_code=503,
            )

        normalized_client = client_type.lower().strip()
        if normalized_client not in _ALLOWED_CLIENT_TYPES:
            raise OAuthError("client must be either 'web' or 'vscode'.", status_code=400)

        validated_redirect = validate_extension_redirect_uri(redirect_uri)
        state = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        self._pending_states[state] = _OAuthStateRecord(
            state=state,
            created_at=now,
            expires_at=now + self._state_ttl,
            client_type=normalized_client,
            redirect_uri=validated_redirect,
            code_challenge=code_challenge.strip() if code_challenge else None,
        )

        params = {
            "client_id": self._settings.GITHUB_CLIENT_ID,
            "redirect_uri": self._settings.GITHUB_CALLBACK_URL,
            "state": state,
        }
        base_oauth = validate_github_url(
            f"{self._settings.GITHUB_OAUTH_URL}/login/oauth/authorize",
            self._settings.get_allowed_github_hosts(),
            require_https=True,
        )
        return f"{base_oauth}?{urlencode(params)}", state

    def create_installation_setup_url(self, *, state: str | None = None) -> str:
        """Build the GitHub App installation URL using the configured app slug."""
        if not self._settings.GITHUB_APP_SLUG:
            raise OAuthError(
                "GITHUB_APP_SLUG is not configured on the server.",
                status_code=503,
            )
        base_url = validate_github_url(
            f"{self._settings.GITHUB_OAUTH_URL}/apps/{self._settings.GITHUB_APP_SLUG}/installations/new",
            self._settings.get_allowed_github_hosts(),
            require_https=True,
        )
        if state:
            return f"{base_url}?{urlencode({'state': state})}"
        return base_url

    def _consume_state(self, state: str | None) -> _OAuthStateRecord:
        if not state:
            raise OAuthError("Missing OAuth state parameter.", status_code=400, error_code="missing_state")

        record = self._pending_states.pop(state, None)
        if record is None:
            raise OAuthError(
                "Invalid or already consumed OAuth state.",
                status_code=400,
                error_code="invalid_state",
            )
        if datetime.now(timezone.utc) >= record.expires_at:
            raise OAuthError(
                "OAuth state has expired; please restart authentication.",
                status_code=400,
                error_code="expired_state",
            )
        return record

    async def _post_oauth_token_endpoint(self, form_data: dict[str, str]) -> dict[str, Any]:
        token_url = validate_github_url(
            f"{self._settings.GITHUB_OAUTH_URL}/login/oauth/access_token",
            self._settings.get_allowed_github_hosts(),
            require_https=True,
        )
        client = await self._get_oauth_client()
        try:
            response = await client.post(
                token_url,
                data=form_data,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "Dependency-Doctor/1.0",
                },
            )
        except httpx.TimeoutException as exc:
            raise OAuthError("Timed out contacting GitHub OAuth token endpoint.", status_code=504) from exc
        except httpx.RequestError as exc:
            raise OAuthError(
                f"Network error contacting GitHub OAuth endpoint: {type(exc).__name__}",
                status_code=502,
            ) from exc

        if response.status_code >= 500:
            raise OAuthError("GitHub OAuth service is temporarily unavailable.", status_code=502)
        if response.status_code >= 400:
            raise OAuthError("GitHub rejected OAuth token exchange request.", status_code=400)

        payload = response.json()
        if not isinstance(payload, dict):
            raise OAuthError("Invalid JSON response from GitHub OAuth endpoint.", status_code=502)

        if "error" in payload:
            error_code = str(payload.get("error") or "oauth_error")
            desc = str(payload.get("error_description") or error_code)
            raise OAuthError(
                f"GitHub OAuth error ({error_code}): {desc}",
                status_code=400,
                error_code=error_code,
            )

        if not payload.get("access_token"):
            raise OAuthError("GitHub OAuth response did not include an access token.", status_code=502)

        return payload

    async def exchange_code_for_tokens(self, code: str) -> dict[str, Any]:
        """Exchange a GitHub OAuth authorization code for user access/refresh tokens."""
        if not code or not code.strip():
            raise OAuthError("Missing OAuth authorization code.", status_code=400)
        try:
            client_id, client_secret = self._settings.require_oauth_credentials()
        except Exception as exc:
            raise OAuthError(str(exc), status_code=503) from exc

        return await self._post_oauth_token_endpoint(
            {
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code.strip(),
                "redirect_uri": self._settings.GITHUB_CALLBACK_URL,
            }
        )

    async def refresh_user_token(self, refresh_token: str) -> dict[str, Any]:
        """Refresh an expiring GitHub App user access token."""
        try:
            client_id, client_secret = self._settings.require_oauth_credentials()
        except Exception as exc:
            raise OAuthError(str(exc), status_code=503) from exc

        return await self._post_oauth_token_endpoint(
            {
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            }
        )

    async def fetch_authenticated_user(self, user_token: str) -> GitHubUserInfo:
        """Retrieve authenticated user profile from GitHub REST API."""
        raw = await self._api_client.get("/user", token=user_token)
        if not isinstance(raw, dict) or raw.get("id") is None or not raw.get("login"):
            raise GitHubAuthenticationError("GitHub /user response was incomplete.")
        return GitHubUserInfo(
            id=int(raw["id"]),
            login=str(raw["login"]),
            name=raw.get("name"),
            email=raw.get("email"),
            avatar_url=raw.get("avatar_url"),
            html_url=raw.get("html_url"),
        )

    async def ensure_valid_user_token(self, session: UserSession) -> str:
        """Return a valid user access token, refreshing it automatically if needed."""
        if not session.is_user_token_expiring():
            return session.access_token

        if not session.refresh_token:
            self._session_manager.revoke_session(session.session_id)
            raise SessionError(
                "GitHub user token expired and no refresh token is available; please sign in again.",
                status_code=401,
            )

        if (
            session.refresh_token_expires_at is not None
            and datetime.now(timezone.utc) >= session.refresh_token_expires_at
        ):
            self._session_manager.revoke_session(session.session_id)
            raise SessionError(
                "GitHub refresh token has expired; please sign in again.",
                status_code=401,
            )

        try:
            token_payload = await self.refresh_user_token(session.refresh_token)
        except OAuthError as exc:
            self._session_manager.revoke_session(session.session_id)
            raise SessionError(
                "Failed to refresh GitHub user token; please sign in again.",
                status_code=401,
            ) from exc

        updated = self._session_manager.update_session_tokens(
            session.session_id,
            access_token=str(token_payload["access_token"]),
            refresh_token=token_payload.get("refresh_token"),
            token_expires_in=token_payload.get("expires_in"),
            refresh_token_expires_in=token_payload.get("refresh_token_expires_in"),
        )
        return updated.access_token

    async def handle_callback(
        self,
        *,
        code: str | None,
        state: str | None,
        error: str | None = None,
        error_description: str | None = None,
    ) -> CallbackResult:
        """Process the OAuth callback, authenticate the user, and create a session."""
        if error:
            # Consume state if present so denied flows cannot be replayed either.
            if state:
                self._pending_states.pop(state, None)
            raise OAuthError(
                error_description or f"GitHub authorization failed: {error}",
                status_code=403 if error == "access_denied" else 400,
                error_code=error,
            )

        state_record = self._consume_state(state)
        if not code:
            raise OAuthError("Missing authorization code in GitHub callback.", status_code=400)

        token_payload = await self.exchange_code_for_tokens(code)
        access_token = str(token_payload["access_token"])
        user = await self.fetch_authenticated_user(access_token)

        session = self._session_manager.create_session(
            user=user,
            access_token=access_token,
            refresh_token=token_payload.get("refresh_token"),
            token_expires_in=token_payload.get("expires_in"),
            refresh_token_expires_in=token_payload.get("refresh_token_expires_in"),
        )

        handoff_code: str | None = None
        if state_record.client_type == "vscode":
            handoff_code = self._session_manager.create_handoff_code(
                session.session_id,
                code_challenge=state_record.code_challenge,
            )

        logger.info("Authenticated GitHub user login=%s client_type=%s", user.login, state_record.client_type)
        return CallbackResult(
            session=session,
            public_session=session.to_public(),
            client_type=state_record.client_type,
            handoff_code=handoff_code,
            redirect_uri=state_record.redirect_uri,
        )
