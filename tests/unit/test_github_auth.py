"""Unit tests for GitHub App JWT authentication."""

from __future__ import annotations

from pathlib import Path

import jwt
import pytest

from cloud.config import Settings
from cloud.github.exceptions import GitHubAuthenticationError
from cloud.github.github_auth import GitHubAppAuth, MAX_GITHUB_JWT_LIFETIME_SECONDS


def test_generate_jwt_success(
    test_settings: Settings,
    test_rsa_keypair: tuple[str, str],
) -> None:
    _, public_pem = test_rsa_keypair
    auth = GitHubAppAuth(settings=test_settings)

    fixed_now = 1_760_000_000
    token = auth.generate_jwt(now=fixed_now)

    decoded = jwt.decode(
        token,
        public_pem,
        algorithms=["RS256"],
        options={"verify_exp": False},
    )
    assert decoded["iss"] == "999001"
    assert decoded["iat"] == fixed_now - 60
    assert decoded["exp"] == fixed_now + 510
    assert decoded["exp"] - decoded["iat"] <= MAX_GITHUB_JWT_LIFETIME_SECONDS


def test_missing_private_key_raises_authentication_error(tmp_path: Path) -> None:
    missing_path = tmp_path / "does-not-exist.pem"
    settings = Settings(
        _env_file=None,
        GITHUB_APP_ID="12345",
        GITHUB_PRIVATE_KEY_PATH=str(missing_path),
    )
    auth = GitHubAppAuth(settings=settings)

    with pytest.raises(GitHubAuthenticationError, match="not found"):
        auth.generate_jwt()


def test_invalid_private_key_pem_raises_authentication_error(tmp_path: Path) -> None:
    bad_key = tmp_path / "invalid.pem"
    bad_key.write_text("not-a-valid-pem-key", encoding="utf-8")
    settings = Settings(
        _env_file=None,
        GITHUB_APP_ID="12345",
        GITHUB_PRIVATE_KEY_PATH=str(bad_key),
    )
    auth = GitHubAppAuth(settings=settings)

    with pytest.raises(GitHubAuthenticationError, match="Invalid GitHub App private key"):
        auth.generate_jwt()


def test_missing_app_id_raises_authentication_error(private_key_file: Path) -> None:
    settings = Settings(
        _env_file=None,
        GITHUB_APP_ID=None,
        GITHUB_CLIENT_ID=None,
        GITHUB_PRIVATE_KEY_PATH=str(private_key_file),
    )
    auth = GitHubAppAuth(settings=settings)

    with pytest.raises(GitHubAuthenticationError, match="GITHUB_APP_ID"):
        auth.generate_jwt()


def test_jwt_lifetime_cannot_exceed_github_maximum(test_settings: Settings) -> None:
    with pytest.raises(ValueError, match="cannot exceed"):
        GitHubAppAuth(settings=test_settings, jwt_ttl_seconds=560, clock_skew_seconds=60)
