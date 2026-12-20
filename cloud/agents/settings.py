"""Shared by the two services. Loading settings never initializes Gemini."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class AgentSettings(BaseSettings):
    AI_ENABLED: bool = False
    AI_TIMEOUT_SECONDS: float = Field(default=30, gt=0, le=120)
    GEMINI_API_KEY: SecretStr | None = None
    GEMINI_MODEL_ID: str | None = "gemini-3.5-flash-lite"
