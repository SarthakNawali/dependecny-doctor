"""Adapter forwarding validated GitHub RepositorySnapshots to Developer 1's core engine."""

from __future__ import annotations

from typing import Any

import httpx

from cloud.config import Settings, get_settings
from cloud.github.exceptions import GitHubError
from cloud.github.models import RepositorySnapshot
from cloud.github.snapshot_validator import SnapshotValidationError, SnapshotValidator
from cloud.utils.logger import get_logger

logger = get_logger(__name__)


class CoreEngineError(GitHubError):
    """Raised when Developer 1's core analysis engine rejects or fails to process a snapshot."""


class AnalysisAdapter:
    """Adapts GitHub RepositorySnapshots for Developer 1's core static analysis engine."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        validator: SnapshotValidator | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        use_in_process: bool = False,
    ) -> None:
        self._settings = settings or get_settings()
        self._validator = validator or SnapshotValidator(settings=self._settings)
        self._transport = transport
        self._use_in_process = use_in_process
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self._settings.LOCAL_API_URL.rstrip("/"),
                timeout=httpx.Timeout(self._settings.SNAPSHOT_OPERATION_TIMEOUT),
                follow_redirects=False,
                transport=self._transport,
            )
        return self._client

    async def close(self) -> None:
        """Close the underlying HTTPX client."""
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    def to_engine_payload(
        self,
        snapshot: RepositorySnapshot,
        *,
        require_complete: bool = True,
    ) -> dict[str, Any]:
        """Validate snapshot completeness and serialize to GitHubAnalysisRequest JSON."""
        report = self._validator.validate(snapshot, require_complete=require_complete)
        if not report.valid:
            raise SnapshotValidationError(
                f"Snapshot cannot be analyzed: {'; '.join(report.errors)}",
                status_code=422,
                detail="; ".join(report.errors),
            )
        return snapshot.model_dump(mode="json")

    def analyze_in_process(
        self,
        snapshot: RepositorySnapshot,
        *,
        focus: str | None = None,
        require_complete: bool = True,
    ) -> dict[str, Any]:
        """Run Developer 1's core analysis pipeline directly in-process."""
        payload = self.to_engine_payload(snapshot, require_complete=require_complete)
        try:
            from backend.models.api import GitHubAnalysisRequest
            from backend.routes.analysis import analyze
            from backend.utils.exceptions import AnalysisError
        except ImportError as exc:
            raise CoreEngineError(
                "Core analysis engine (backend) is not available in this environment.",
                status_code=503,
            ) from exc

        try:
            request_model = GitHubAnalysisRequest.model_validate(payload)
            response = analyze(request_model, focus)
        except AnalysisError as exc:
            raise CoreEngineError(exc.detail, status_code=exc.status, detail=exc.code) from exc
        except ValueError as exc:
            raise SnapshotValidationError(str(exc), status_code=422) from exc

        return response.model_dump(mode="json")

    async def analyze_via_http(
        self,
        snapshot: RepositorySnapshot,
        *,
        focus: str | None = None,
        require_complete: bool = True,
    ) -> dict[str, Any]:
        """Forward validated snapshot JSON to POST {LOCAL_API_URL}/analyze/github."""
        payload = self.to_engine_payload(snapshot, require_complete=require_complete)
        params = {"focus": focus} if focus else None
        client = await self._get_client()

        try:
            response = await client.post("/analyze/github", json=payload, params=params)
        except httpx.TimeoutException as exc:
            raise CoreEngineError(
                "Core analysis engine timed out while analyzing snapshot.",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise CoreEngineError(
                f"Core analysis engine at {self._settings.LOCAL_API_URL} is unavailable: {type(exc).__name__}.",
                status_code=503,
            ) from exc

        if 200 <= response.status_code < 300:
            data = response.json()
            if not isinstance(data, dict):
                raise CoreEngineError(
                    "Core analysis engine returned an unexpected response format.",
                    status_code=502,
                )
            return data

        detail: str | None = None
        try:
            err_body = response.json()
            if isinstance(err_body, dict):
                detail = str(err_body.get("detail") or err_body.get("error") or "")
        except Exception:
            detail = None

        raise CoreEngineError(
            detail or f"Core analysis engine returned HTTP {response.status_code}.",
            status_code=response.status_code,
            detail=detail,
        )

    async def analyze_snapshot(
        self,
        snapshot: RepositorySnapshot,
        *,
        focus: str | None = None,
        require_complete: bool = True,
    ) -> dict[str, Any]:
        """Execute deterministic static analysis via configured transport or in-process engine."""
        if self._use_in_process and self._transport is None:
            return self.analyze_in_process(
                snapshot,
                focus=focus,
                require_complete=require_complete,
            )

        try:
            return await self.analyze_via_http(
                snapshot,
                focus=focus,
                require_complete=require_complete,
            )
        except CoreEngineError as exc:
            # If the separate local engine HTTP server is not running and no explicit mock transport
            # was injected, fall back cleanly to the in-process backend pipeline when importable.
            if exc.status_code == 503 and self._transport is None:
                logger.info(
                    "Local analysis HTTP service unavailable; falling back to in-process core engine."
                )
                return self.analyze_in_process(
                    snapshot,
                    focus=focus,
                    require_complete=require_complete,
                )
            raise
