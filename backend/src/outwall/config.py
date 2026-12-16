"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings for the Outwall API service."""

    model_config = SettingsConfigDict(
        env_prefix="OUTWALL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(
        default="sqlite+pysqlite:///./data/outwall.db",
        validation_alias=AliasChoices("DATABASE_URL", "OUTWALL_DATABASE_URL"),
    )
    default_user_id: str = "local-default"
    usd_to_cad: float = 1.38
    seed_file: Path = _BACKEND_DIR / "seed" / "defaults.json"
    http_timeout_seconds: float = 20.0
    http_min_interval_seconds: float = 0.25
    detail_fetch_max_workers: int = 4


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
