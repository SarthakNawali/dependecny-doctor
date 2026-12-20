"""Construct the optional Gemini model only for an explicitly enabled diagnosis."""

from __future__ import annotations

import inspect
from typing import Any

from cloud.agents.settings import AgentSettings


def create_model(settings: AgentSettings):
    """Build a configured Strands GeminiModel using the configured API key."""
    from google import genai
    from google.genai import types
    from strands.models.gemini import GeminiModel

    api_key = (
        settings.GEMINI_API_KEY.get_secret_value().strip()
        if settings.GEMINI_API_KEY is not None
        else ""
    )
    if not api_key or not settings.GEMINI_MODEL_ID:
        raise ValueError("Missing Gemini configuration")

    timeout_ms = max(1000, int(settings.AI_TIMEOUT_SECONDS * 1000))
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )
    return GeminiModel(
        client=client,
        model_id=settings.GEMINI_MODEL_ID,
        params={"temperature": 0.0},
    )


async def close_model(model: Any) -> None:
    """Close any underlying Gemini HTTP clients opened for a single diagnosis call."""
    client = getattr(model, "_custom_client", None)
    if client is None:
        return

    aio = getattr(client, "aio", None)
    aclose = getattr(aio, "aclose", None) if aio is not None else None
    if callable(aclose):
        maybe_coro = aclose()
        if inspect.isawaitable(maybe_coro):
            await maybe_coro

    close = getattr(client, "close", None)
    if callable(close):
        close()
