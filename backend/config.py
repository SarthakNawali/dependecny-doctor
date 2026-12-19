"""Settings for the local Dependency Doctor backend."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from cloud.agents.settings import AgentSettings


class Settings(AgentSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # The cloud module shares the root .env.
    )

    APP_NAME: str = "DependencyDoctor"
    APP_ENV: str = "development"
    DEBUG: bool = False
    BACKEND_HOST: str = "127.0.0.1"
    BACKEND_PORT: int = Field(default=8000, ge=1, le=65535)
    SNAPSHOT_MAX_FILES: int = Field(default=2000, ge=1)
    SNAPSHOT_MAX_FILE_KB: int = Field(default=1024, ge=1)
