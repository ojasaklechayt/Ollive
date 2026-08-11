"""
Application settings loaded from environment variables (or a `.env` file).

`pydantic-settings` automatically reads the DATABASE_URL and CORS_ORIGINS
env vars.  The `.env` file is optional — Docker Compose injects the values
directly via the `environment:` block in docker-compose.yml.

The module-level `settings` singleton is imported everywhere configuration
is needed so there is a single source of truth.
"""

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration for the API service."""

    database_url: str = "postgresql+asyncpg://postgres:postgres@db:5432/ollive"
    cors_origins: str = "http://localhost:5173"
    ingest_base_url: str = "http://localhost:8000"
    redis_url: str = "redis://redis:6379"
    ingest_token: str  # required — process exits if INGEST_TOKEN is missing or empty

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("ingest_token", mode="before")
    @classmethod
    def ingest_token_not_empty(cls, v: object) -> object:
        if not str(v).strip():
            raise ValueError("INGEST_TOKEN must not be empty")
        return v

    @property
    def cors_origins_list(self) -> list[str]:
        """Split the comma-separated CORS_ORIGINS string into a list.

        Supports multiple origins, e.g. `http://localhost:5173,https://app.example.com`.
        """
        return [o.strip() for o in self.cors_origins.split(",")]


# Module-level singleton — imported by other modules as `from app.config import settings`.
settings = Settings()
