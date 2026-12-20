"""Shared pytest fixtures generating ephemeral test RSA keys and mocked GitHub settings."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from cloud.config import Settings, clear_settings_cache

        
def generate_test_rsa_keypair() -> tuple[str, str]:
    """Generate an ephemeral 2048-bit RSA private/public PEM pair for unit tests."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return private_pem, public_pem


@pytest.fixture(scope="session")
def test_rsa_keypair() -> tuple[str, str]:
    """Session-scoped ephemeral RSA keypair for JWT tests."""
    return generate_test_rsa_keypair()


@pytest.fixture()
def private_key_file(tmp_path: Path, test_rsa_keypair: tuple[str, str]) -> Path:
    """Write an ephemeral RSA private key to a temporary PEM file."""
    private_pem, _ = test_rsa_keypair
    key_path = tmp_path / "test-app.private-key.pem"
    key_path.write_text(private_pem, encoding="utf-8")
    return key_path


@pytest.fixture()
def test_settings(private_key_file: Path) -> Settings:
    """Create isolated Settings using temporary test credentials."""
    clear_settings_cache()
    return Settings(
        _env_file=None,
        GITHUB_APP_ID="999001",
        GITHUB_CLIENT_ID="Iv1.testclientid",
        GITHUB_CLIENT_SECRET="test-client-secret-value",
        GITHUB_APP_SLUG="dependency-doctor-test",
        GITHUB_INSTALLATION_ID=123456,
        GITHUB_PRIVATE_KEY_PATH=str(private_key_file),
        GITHUB_API_URL="https://api.github.com",
        GITHUB_OAUTH_URL="https://github.com",
        GITHUB_CALLBACK_URL="http://127.0.0.1:8001/auth/github/callback",
        SESSION_SECRET="unit-test-session-secret-0123456789abcdef",
        SESSION_EXPIRY_MINUTES=60,
        GITHUB_REQUEST_TIMEOUT=5.0,
        MAX_REPOSITORY_SIZE_MB=5,
        MAX_SOURCE_FILE_SIZE_KB=64,
        MAX_SOURCE_FILES=100,
    )


def encode_b64(text: str) -> str:
    """Encode UTF-8 text as base64 string matching GitHub blob responses."""
    return base64.b64encode(text.encode("utf-8")).decode("ascii")
