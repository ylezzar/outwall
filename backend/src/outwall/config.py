"""Application configuration using Pydantic Settings."""

import json
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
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
    workday_min_interval_seconds: float = 2.5
    workday_cooldown_seconds: float = 900.0
    workday_circuit_threshold: int = 2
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

    # Slice 5 Background Scoring Queue, Scheduler, Notifications & Static SPA
    workers_enabled: bool = True
    scoring_rpm: int = 12
    scoring_min_interval_seconds: float = 0.0
    scoring_fallback_chain: str = ""
    scoring_fallback_failure_threshold: int = 3
    scoring_default_cooldown_seconds: float = 60.0
    scoring_quota_cooldown_seconds: float = 3600.0
    scoring_lease_ttl_seconds: int = 120
    scoring_stale_item_ttl_seconds: int = 300
    schedule_lock_ttl_seconds: int = 1800
    scheduler_poll_seconds: float = 15.0

    # Local SQLite snapshots (periodic online backups; copy off-host separately)
    backup_enabled: bool = True
    backup_dir: Path = Path("data/backups")
    backup_interval_hours: float = Field(default=24.0, gt=0)
    backup_keep: int = Field(default=7, ge=1)
    backup_poll_seconds: float = Field(default=60.0, gt=0)

    @field_validator("backup_dir", mode="after")
    @classmethod
    def _expand_backup_dir(cls, value: Path) -> Path:
        return value.expanduser()

    static_dir: Path | None = None
    public_url: str = "http://localhost:8000"

    # SerpApi Google Jobs connector (.env / environment only; never stored in DB)
    serpapi_api_key: str | None = None

    # Digest Notifications (.env / environment only; never stored in DB or exposed by API)
    notify_webhook_url: str | None = None
    notify_webhook_bearer_token: str | None = None
    notify_ntfy_url: str | None = None
    notify_ntfy_token: str | None = None
    notify_ntfy_priority: str = "default"
    notify_smtp_host: str | None = None
    notify_smtp_port: int = 587
    notify_smtp_username: str | None = None
    notify_smtp_password: str | None = None
    notify_smtp_from: str | None = None
    notify_smtp_to: str | None = None
    notify_smtp_use_tls: bool = True

    # Slice 4 Resume Tailoring Studio & local-only candidate header
    # (never stored in Dossier or sent to LLM)
    tailor_provider: str | None = None
    tailor_output_dir: Path = Path("data/resumes")
    typst_bin: str = "typst"
    tailor_max_questions: int = 5
    tailor_max_compile_attempts: int = Field(default=4, ge=1, le=10)
    tailor_target_min_fill_ratio: float = Field(default=0.90, ge=0.0, le=1.0)
    tailor_max_expansion_passes: int = Field(default=1, ge=0, le=3)
    resume_candidate_name: str | None = None
    resume_candidate_email: str | None = None
    resume_candidate_phone: str | None = None
    resume_candidate_location: str | None = None
    resume_candidate_linkedin: str | None = None
    resume_candidate_github: str | None = None
    resume_candidate_website: str | None = None

    # Web PWA CORS origins (comma-separated or JSON array in OUTWALL_CORS_ORIGINS)
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173"
    )

    @property
    def cors_origins_list(self) -> list[str]:
        """Return normalized allowed CORS origins."""
        raw = self.cors_origins.strip()
        if not raw:
            return []
        if raw.startswith("["):
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        return [item.strip() for item in raw.split(",") if item.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
