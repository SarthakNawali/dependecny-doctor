"""GitHub App JWT generation using RS256 and private key validation."""

from __future__ import annotations

import time
from pathlib import Path

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from cloud.config import ConfigurationError, Settings, get_settings
from cloud.github.exceptions import GitHubAuthenticationError
from cloud.utils.logger import get_logger

logger = get_logger(__name__)

# GitHub enforces a maximum JWT lifetime of 10 minutes (600 seconds) between iat and exp.
MAX_GITHUB_JWT_LIFETIME_SECONDS = 600
DEFAULT_CLOCK_SKEW_SECONDS = 60
DEFAULT_JWT_TTL_SECONDS = 510  # iat = now - 60, exp = now + 510 -> 570s total lifetime


class GitHubAppAuth:
    """Generates short-lived RS256 JWTs for authenticating as a GitHub App."""

    def __init__(
        self,
        *,
        app_id: str | None = None,
        private_key_path: str | Path | None = None,
        private_key_pem: str | bytes | None = None,
        settings: Settings | None = None,
        jwt_ttl_seconds: int = DEFAULT_JWT_TTL_SECONDS,
        clock_skew_seconds: int = DEFAULT_CLOCK_SKEW_SECONDS,
    ) -> None:
        self._settings = settings or get_settings()
        self._app_id = app_id
        self._private_key_path = Path(private_key_path) if private_key_path else None
        self._private_key_pem = private_key_pem
        self._cached_private_key: RSAPrivateKey | None = None

        if clock_skew_seconds < 0 or clock_skew_seconds > 120:
            raise ValueError("clock_skew_seconds must be between 0 and 120.")
        if jwt_ttl_seconds <= 0:
            raise ValueError("jwt_ttl_seconds must be positive.")
        if jwt_ttl_seconds + clock_skew_seconds > MAX_GITHUB_JWT_LIFETIME_SECONDS:
            raise ValueError(
                f"Total JWT lifetime (jwt_ttl_seconds + clock_skew_seconds) cannot exceed "
                f"{MAX_GITHUB_JWT_LIFETIME_SECONDS} seconds."
            )

        self._jwt_ttl_seconds = jwt_ttl_seconds
        self._clock_skew_seconds = clock_skew_seconds

    def _get_issuer(self) -> str:
        if self._app_id:
            return self._app_id
        try:
            return self._settings.get_github_app_issuer()
        except ConfigurationError as exc:
            raise GitHubAuthenticationError(str(exc)) from exc

    def _load_private_key(self) -> RSAPrivateKey:
        if self._cached_private_key is not None:
            return self._cached_private_key

        pem_bytes: bytes
        if self._private_key_pem is not None:
            pem_bytes = (
                self._private_key_pem.encode("utf-8")
                if isinstance(self._private_key_pem, str)
                else self._private_key_pem
            )
        else:
            key_path: Path
            if self._private_key_path is not None:
                key_path = self._private_key_path
                if not key_path.is_file():
                    raise GitHubAuthenticationError(
                        f"GitHub App private key file not found at '{key_path}'."
                    )
            else:
                try:
                    key_path = self._settings.resolve_private_key_path()
                except ConfigurationError as exc:
                    raise GitHubAuthenticationError(str(exc)) from exc

            try:
                pem_bytes = key_path.read_bytes()
            except OSError as exc:
                raise GitHubAuthenticationError(
                    f"Unable to read GitHub App private key file: {exc}"
                ) from exc

        if not pem_bytes.strip():
            raise GitHubAuthenticationError("GitHub App private key file is empty.")

        try:
            loaded_key = load_pem_private_key(pem_bytes, password=None)
        except Exception as exc:
            raise GitHubAuthenticationError(
                "Invalid GitHub App private key format; expected an unencrypted PEM RSA private key."
            ) from exc

        if not isinstance(loaded_key, RSAPrivateKey):
            raise GitHubAuthenticationError(
                "GitHub App private key must be an RSA key for RS256 signing."
            )

        self._cached_private_key = loaded_key
        return loaded_key

    def validate_credentials(self) -> None:
        """Validate issuer and private key presence without exposing secret contents."""
        self._get_issuer()
        self._load_private_key()

    def generate_jwt(self, *, now: int | None = None) -> str:
        """Generate an RS256-signed GitHub App JWT with iat, exp, and iss claims."""
        issuer = self._get_issuer()
        private_key = self._load_private_key()
        current_ts = int(now if now is not None else time.time())

        payload = {
            "iat": current_ts - self._clock_skew_seconds,
            "exp": current_ts + self._jwt_ttl_seconds,
            "iss": issuer,
        }
        try:
            token = jwt.encode(payload, private_key, algorithm="RS256")
        except Exception as exc:
            raise GitHubAuthenticationError("Failed to sign GitHub App JWT.") from exc

        logger.debug("Generated GitHub App JWT for issuer=%s", issuer)
        return token
