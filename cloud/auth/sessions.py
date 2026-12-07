"""Server-side application session and extension login handoff management.

Note for production deployments:
    This module stores sessions and short-lived handoff codes in process memory for
    the single-instance hackathon MVP. In a multi-instance production deployment,
    replace this in-memory store with a shared encrypted store (such as Redis).
"""

from __future__ import annotations

import hashlib
import base64
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel

from cloud.github.models import GitHubUserInfo
from cloud.utils.security import constant_time_equals


class SessionError(Exception):
    """Base error for session validation and lifecycle failures."""

    def __init__(self, message: str, *, status_code: int = 401) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class SessionNotFoundError(SessionError):
    """Raised when a session ID is missing or unknown."""


class SessionExpiredError(SessionError):
    """Raised when an application session has expired."""


class HandoffExchangeError(SessionError):
    """Raised when a VS Code extension handoff code is invalid, expired, or mismatched."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=400)


@dataclass(slots=True)
class UserSession:
    """Server-side session associating a session ID with a GitHub user and tokens."""

    session_id: str
    user: GitHubUserInfo
    access_token: str
    created_at: datetime
    expires_at: datetime
    refresh_token: str | None = None
    token_expires_at: datetime | None = None
    refresh_token_expires_at: datetime | None = None

    def is_expired(self, *, now: datetime | None = None) -> bool:
        current = now or datetime.now(timezone.utc)
        return current >= self.expires_at

    def is_user_token_expiring(self, *, buffer_seconds: int = 60, now: datetime | None = None) -> bool:
        if self.token_expires_at is None:
            return False
        current = now or datetime.now(timezone.utc)
        return (self.token_expires_at - timedelta(seconds=buffer_seconds)) <= current

    def to_public(self) -> PublicSessionInfo:
        """Return a client-safe view containing no GitHub or refresh tokens."""
        return PublicSessionInfo(
            authenticated=True,
            user=self.user,
            expires_at=self.expires_at.isoformat(),
        )


class PublicSessionInfo(BaseModel):
    """Client-safe session status payload (never contains tokens)."""

    authenticated: bool
    user: GitHubUserInfo
    expires_at: str


@dataclass(slots=True)
class _PendingExtensionHandoff:
    code: str
    session_id: str
    expires_at: datetime
    code_challenge: str | None = None


def _compute_s256_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


class SessionManager:
    """In-memory session store for local development and single-instance deployments."""

    def __init__(self, *, session_expiry_minutes: int = 60) -> None:
        self._session_expiry = timedelta(minutes=max(1, session_expiry_minutes))
        self._sessions: dict[str, UserSession] = {}
        self._handoffs: dict[str, _PendingExtensionHandoff] = {}

    def create_session(
        self,
        *,
        user: GitHubUserInfo,
        access_token: str,
        refresh_token: str | None = None,
        token_expires_in: int | None = None,
        refresh_token_expires_in: int | None = None,
    ) -> UserSession:
        """Create and store a new server-side user session."""
        now = datetime.now(timezone.utc)
        session_id = secrets.token_urlsafe(32)

        token_expires_at = (
            now + timedelta(seconds=int(token_expires_in))
            if token_expires_in is not None
            else None
        )
        refresh_expires_at = (
            now + timedelta(seconds=int(refresh_token_expires_in))
            if refresh_token_expires_in is not None
            else None
        )

        session = UserSession(
            session_id=session_id,
            user=user,
            access_token=access_token,
            refresh_token=refresh_token,
            created_at=now,
            expires_at=now + self._session_expiry,
            token_expires_at=token_expires_at,
            refresh_token_expires_at=refresh_expires_at,
        )
        self._sessions[session_id] = session
        return session

    def get_session(self, session_id: str) -> UserSession | None:
        """Retrieve an active session or None if missing/expired."""
        if not session_id:
            return None
        session = self._sessions.get(session_id)
        if session is None:
            return None
        if session.is_expired():
            self._sessions.pop(session_id, None)
            return None
        return session

    def require_session(self, session_id: str | None) -> UserSession:
        """Validate a session ID and raise SessionError if missing or expired."""
        if not session_id:
            raise SessionNotFoundError("Authentication required: missing session token.")
        session = self._sessions.get(session_id)
        if session is None:
            raise SessionNotFoundError("Invalid or revoked session.")
        if session.is_expired():
            self._sessions.pop(session_id, None)
            raise SessionExpiredError("Session has expired; please sign in again.")
        return session

    def update_session_tokens(
        self,
        session_id: str,
        *,
        access_token: str,
        refresh_token: str | None = None,
        token_expires_in: int | None = None,
        refresh_token_expires_in: int | None = None,
    ) -> UserSession:
        """Update stored GitHub tokens on an existing active session."""
        session = self.require_session(session_id)
        now = datetime.now(timezone.utc)
        session.access_token = access_token
        if refresh_token is not None:
            session.refresh_token = refresh_token
        if token_expires_in is not None:
            session.token_expires_at = now + timedelta(seconds=int(token_expires_in))
        if refresh_token_expires_in is not None:
            session.refresh_token_expires_at = now + timedelta(seconds=int(refresh_token_expires_in))
        return session

    def revoke_session(self, session_id: str | None) -> bool:
        """Remove a session and any pending handoff codes bound to it."""
        if not session_id:
            return False
        removed = self._sessions.pop(session_id, None) is not None
        stale_codes = [
            code for code, handoff in self._handoffs.items() if handoff.session_id == session_id
        ]
        for code in stale_codes:
            self._handoffs.pop(code, None)
        return removed

    def create_handoff_code(
        self,
        session_id: str,
        *,
        code_challenge: str | None = None,
        ttl_seconds: int = 120,
    ) -> str:
        """Issue a short-lived, single-use handoff code for VS Code extension login."""
        self.require_session(session_id)
        code = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        self._handoffs[code] = _PendingExtensionHandoff(
            code=code,
            session_id=session_id,
            expires_at=now + timedelta(seconds=max(10, min(ttl_seconds, 300))),
            code_challenge=code_challenge,
        )
        return code

    def exchange_handoff_code(
        self,
        code: str,
        *,
        code_verifier: str | None = None,
    ) -> UserSession:
        """Consume a single-use handoff code and return the bound UserSession."""
        if not code:
            raise HandoffExchangeError("Handoff code is required.")

        handoff = self._handoffs.pop(code, None)
        if handoff is None:
            raise HandoffExchangeError("Invalid or already used extension handoff code.")

        if datetime.now(timezone.utc) >= handoff.expires_at:
            raise HandoffExchangeError("Extension handoff code has expired.")

        if handoff.code_challenge:
            if not code_verifier:
                raise HandoffExchangeError("Missing code_verifier for PKCE handoff exchange.")
            computed = _compute_s256_challenge(code_verifier)
            if not constant_time_equals(computed, handoff.code_challenge):
                raise HandoffExchangeError("Invalid code_verifier for extension handoff code.")

        return self.require_session(handoff.session_id)

    def cleanup_expired(self) -> int:
        """Evict expired sessions and handoff codes; returns total removed entries."""
        now = datetime.now(timezone.utc)
        expired_sessions = [sid for sid, s in self._sessions.items() if s.is_expired(now=now)]
        for sid in expired_sessions:
            self._sessions.pop(sid, None)

        expired_handoffs = [
            code for code, h in self._handoffs.items() if now >= h.expires_at
        ]
        for code in expired_handoffs:
            self._handoffs.pop(code, None)
        return len(expired_sessions) + len(expired_handoffs)
