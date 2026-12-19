"""Base scorer contract, exceptions, and shared dataclasses."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from outwall.schemas import (
    EducationEntry,
    ExperienceHighlight,
    FlareScoreOutput,
    NonExperienceGuardrail,
    RoleArchetype,
    SkillCategory,
    VerifiedFact,
    WorkAuthorization,
)


class ScorerError(Exception):
    """Base error raised by Flare scoring providers."""


class ScorerConfigError(ScorerError):
    """Non-retryable configuration or authentication error (e.g., missing API key)."""


class ScorerTransientError(ScorerError):
    """Retryable upstream error (HTTP 429, 5xx, timeout, transport error)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
        is_quota_exhausted: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        self.is_quota_exhausted = is_quota_exhausted


class ScorerValidationError(ScorerError):
    """Retryable provider response format or Pydantic schema validation failure."""

    def __init__(
        self,
        message: str,
        *,
        partial_results: dict[str, FlareScoreOutput] | None = None,
    ) -> None:
        super().__init__(message)
        self.partial_results: dict[str, FlareScoreOutput] = dict(partial_results or {})


@dataclass(slots=True)
class ScoringJobInput:
    """Normalized job context passed into scorers and hard-rule enforcement."""

    job_id: str
    company_id: str
    title: str
    location_raw: str
    matched_territory: str | None = None
    min_base_floor: int | None = None
    floor_currency: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_status: str = "unlisted"
    pre_score: int = 0
    matched_keywords: list[str] = field(default_factory=list)
    description_text: str | None = None


@dataclass(slots=True)
class ScoringDossierInput:
    """Sanitized candidate Dossier context used for prompt assembly and hard rules."""

    headline: str | None = None
    summary: str | None = None
    work_authorization: WorkAuthorization = field(default_factory=WorkAuthorization)
    role_archetypes: list[RoleArchetype] = field(default_factory=list)
    skills: list[SkillCategory] = field(default_factory=list)
    verified_skills: list[str] = field(default_factory=list)
    experience_highlights: list[ExperienceHighlight] = field(default_factory=list)
    verified_facts: list[VerifiedFact] = field(default_factory=list)
    education: list[EducationEntry] = field(default_factory=list)
    publications: list[str] = field(default_factory=list)
    non_experience_guardrails: list[NonExperienceGuardrail] = field(default_factory=list)
    effective_years_of_experience: int | None = None
    yoe_green_max_overage: int = 2
    yoe_amber_max_overage: int = 4


class BaseFlareScorer(ABC):
    """Abstract base class implemented by all pluggable Flare scoring backends."""

    provider_name: str
    model_name: str

    @abstractmethod
    def score_chunk(
        self,
        jobs: list[ScoringJobInput],
        dossier: ScoringDossierInput,
    ) -> dict[str, FlareScoreOutput]:
        """Evaluate a chunk of jobs against the candidate Dossier."""
