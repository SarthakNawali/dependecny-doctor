"""Shared by the two services. Loading settings never initializes AWS."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class AgentSettings(BaseSettings):
    AI_ENABLED: bool = False
    AI_TIMEOUT_SECONDS: float = Field(default=30, gt=0, le=120)
    AWS_REGION: str = "us-east-1"
    BEDROCK_MODEL_ID: str | None = "amazon.nova-lite-v1:0"
    AWS_ACCESS_KEY_ID: SecretStr | None = None
    AWS_SECRET_ACCESS_KEY: SecretStr | None = None
    AWS_SESSION_TOKEN: SecretStr | None = None
