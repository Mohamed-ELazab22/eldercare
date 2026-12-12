"""Application settings, read from environment variables.

Values come from real environment variables first, then from the `.env` file in the
repository root (never committed; see `.env.example`). Nothing secret has a default here.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# eldercare/backend/app/core/config.py -> parents[3] is the repository root (eldercare/)
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ElderCare API"
    environment: Literal["development", "test", "production"] = "development"
    # Required: e.g. postgresql+psycopg://eldercare:<password>@localhost:5432/eldercare
    database_url: str


@lru_cache
def get_settings() -> Settings:
    """Return the settings object (created once, then reused)."""
    return Settings()
