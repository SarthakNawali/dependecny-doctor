"""Offline verification for Phase 7 cloud production configuration and container entrypoint readiness."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from cloud.config import Settings
from cloud.dependencies import ServiceContainer
from cloud.main import create_app
from cloud.utils.security import redact_secrets

SHARED = Path(__file__).resolve().parents[2] / "shared"


def test_production_settings_cors_and_public_url():
    settings = Settings(
        _env_file=None,
        APP_ENV="production",
        ENABLE_DOCS=False,
        ANALYSIS_IN_PROCESS=True,
        PUBLIC_API_URL="https://api.example.com/",
        CORS_ALLOWED_ORIGINS="https://app.example.com, https://api.example.com",
    )
    assert settings.APP_ENV == "production"
    assert settings.ENABLE_DOCS is False
    assert settings.ANALYSIS_IN_PROCESS is True
    assert settings.PUBLIC_API_URL == "https://api.example.com"
    assert settings.get_cors_allowed_origins() == [
        "https://app.example.com",
        "https://api.example.com",
    ]


def test_redact_secrets_masks_gemini_keys_and_tokens():
    sample = (
        "Authorization: Bearer ghp_1234567890abcdef "
        "gemini=AIzaSyDummyKey1234567890abcdefghij "
        "jwt=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.signature123"
    )
    masked = redact_secrets(sample)
    assert "ghp_1234567890abcdef" not in masked
    assert "AIzaSyDummyKey1234567890abcdefghij" not in masked
    assert "signature123" not in masked
    assert "[REDACTED_GEMINI_API_KEY]" in masked


async def test_cloud_production_app_health_docs_toggle_and_in_process_analysis():
    settings = Settings(
        _env_file=None,
        APP_ENV="production",
        ENABLE_DOCS=False,
        ANALYSIS_IN_PROCESS=True,
        PUBLIC_API_URL="https://api.example.com",
        GITHUB_CALLBACK_URL="https://api.example.com/auth/github/callback",
    )
    services = ServiceContainer.create(settings=settings)
    assert services.analysis_adapter._use_in_process is True

    app = create_app(settings=settings, services=services)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="https://api.example.com",
        ) as client:
            health = await client.get("/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"

            docs = await client.get("/docs")
            assert docs.status_code == 404
            openapi = await client.get("/openapi.json")
            assert openapi.status_code == 200
            assert "/github/analyze" in openapi.json()["paths"]
            assert "/agent/diagnose" in openapi.json()["paths"]

        payload = json.loads((SHARED / "examples/github-snapshot.json").read_text())
        from cloud.github.models import RepositorySnapshot

        snapshot = RepositorySnapshot.model_validate(payload)
        result = await services.analysis_adapter.analyze_snapshot(snapshot)
        assert result["analysis"]["risk"] == "high"
    finally:
        await services.close()
