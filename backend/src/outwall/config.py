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

    # Stage 3 Flare Scoring (API keys via .env / environment only)
    scorer_provider: str = "manual_batch"
    gemini_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_API_KEY", "OUTWALL_GEMINI_API_KEY"),
    )
    gemini_model: str = "gemini-2.5-flash"
    openai_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("OPENAI_API_KEY", "OUTWALL_OPENAI_API_KEY"),
    )
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("ANTHROPIC_API_KEY", "OUTWALL_ANTHROPIC_API_KEY"),
    )
    anthropic_model: str = "claude-sonnet-4-20250514"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.1:8b"
    scoring_chunk_size: int = 5
    scoring_max_retries: int = 3
    scoring_backoff_base_seconds: float = 1.0
    scoring_timeout_seconds: float = 60.0


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
