"""Pydantic v2 request and response schemas for the Outwall REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from outwall.connectors import CONNECTOR_REGISTRY, supported_connector_types


class HealthResponse(BaseModel):
    """Service and database health status."""

    status: str
    database: str
    default_user_id: str


class CompanyCreate(BaseModel):
    """Request payload to register a tracked ATS company portal."""

    id: str = Field(..., min_length=1, max_length=128, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(..., min_length=1, max_length=255)
    connector_type: str = Field(..., min_length=1, max_length=64)
    connector_config_json: dict[str, Any] = Field(default_factory=dict)
    broad_portal: bool = False
    enabled: bool = True

    @field_validator("connector_type")
    @classmethod
    def validate_connector_type(cls, value: str) -> str:
        if value not in CONNECTOR_REGISTRY:
            supported = ", ".join(supported_connector_types())
            raise ValueError(
                f"Unsupported connector_type '{value}'. Supported types: {supported}"
            )
        return value


class CompanyUpdate(BaseModel):
    """Request payload to update an existing tracked company."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    connector_type: str | None = Field(default=None, min_length=1, max_length=64)
    connector_config_json: dict[str, Any] | None = None
    broad_portal: bool | None = None
    enabled: bool | None = None

    @field_validator("connector_type")
    @classmethod
    def validate_connector_type(cls, value: str | None) -> str | None:
        if value is not None and value not in CONNECTOR_REGISTRY:
            supported = ", ".join(supported_connector_types())
            raise ValueError(
                f"Unsupported connector_type '{value}'. Supported types: {supported}"
            )
        return value


class CompanyResponse(BaseModel):
    """Tracked company representation."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    connector_type: str
    connector_config_json: dict[str, Any]
    broad_portal: bool
    enabled: bool
    last_checked_at: datetime | None = None
    last_error: str | None = None


class CompanyCheckRequest(BaseModel):
    """Optional subset of company IDs to health-check."""

    company_ids: list[str] | None = None


class CompanyCheckItem(BaseModel):
    """Per-company live health check result."""

    company_id: str
    ok: bool
    sample_count: int = 0
    note: str = ""
    error: str | None = None


class CompanyCheckResponse(BaseModel):
    """Aggregated company health check results."""

    results: list[CompanyCheckItem]


class TerritoryUpsert(BaseModel):
    """Territory configuration item."""

    slug: str = Field(..., min_length=1, max_length=128)
    label: str = Field(..., min_length=1, max_length=255)
    country: str = Field(..., min_length=2, max_length=16)
    currency: str = Field(..., min_length=3, max_length=8)
    min_base_salary: int = Field(..., ge=0)
    priority: int = Field(default=100, ge=0)
    patterns_json: list[str] = Field(default_factory=list)
    exclude_patterns_json: list[str] = Field(default_factory=list)
    ambiguous_city_json: dict[str, Any] = Field(default_factory=dict)
    state_abbrev: str | None = Field(default=None, max_length=16)


class TerritoryBulkUpdateRequest(BaseModel):
    """Replace user's territories by slug list."""

    territories: list[TerritoryUpsert]


class TerritoryResponse(BaseModel):
    """User-scoped territory representation."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    slug: str
    label: str
    country: str
    currency: str
    min_base_salary: int
    priority: int
    patterns_json: list[str]
    exclude_patterns_json: list[str]
    ambiguous_city_json: dict[str, Any]
    state_abbrev: str | None = None


class ExpeditionCreateRequest(BaseModel):
    """Parameters to trigger an ingestion and Stage-2 filtering expedition."""

    company_ids: list[str] | None = None
    max_batch: int = Field(default=50, ge=1, le=500)


class ExpeditionStats(BaseModel):
    """Funnel telemetry counters and per-company errors for an expedition."""

    raw_fetched: int = 0
    new_unseen: int = 0
    territory_matched: int = 0
    passed_pre_filter: int = 0
    salary_rejected: int = 0
    ready_for_flare: int = 0
    errors: dict[str, str] = Field(default_factory=dict)


class ExpeditionResponse(BaseModel):
    """Persisted expedition record with funnel telemetry."""

    id: str
    triggered_by_user_id: str | None = None
    started_at: datetime
    finished_at: datetime | None = None
    status: str
    company_ids: list[str]
    stats: ExpeditionStats
    raw_fetched: int
    new_unseen: int
    territory_matched: int
    passed_pre_filter: int
    salary_rejected: int
    ready_for_flare: int
    errors: dict[str, str]


class JobSummaryResponse(BaseModel):
    """Summary job view with user triage state."""

    id: str
    company_id: str
    external_id: str
    title: str
    location_raw: str
    locations: list[str]
    team: str | None = None
    url: str
    posted_date: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_raw: str | None = None
    first_seen_at: datetime
    last_seen_at: datetime
    matched_territory_id: str | None = None
    matched_territory: str | None = None
    matched_territories: list[str] = Field(default_factory=list)
    pre_score: int = 0
    matched_keywords: list[str] = Field(default_factory=list)
    salary_status: str = "unlisted"
    triage_status: str
    filter_reason: str | None = None
    flare: str | None = None
    ai_score: int | None = None
    updated_at: datetime


class JobDetailResponse(JobSummaryResponse):
    """Full job detail including description text and Stage-3 AI fields."""

    description_text: str | None = None
    min_base_floor: int | None = None
    floor_currency: str | None = None
    best_archetype: str | None = None
    dealbreakers: list[str] = Field(default_factory=list)
    why_fit: str | None = None
    main_gap: str | None = None
    resume_angle: str | None = None


class JobListResponse(BaseModel):
    """Paginated job listing response."""

    total: int
    limit: int
    offset: int
    items: list[JobSummaryResponse]


class PendingBatchJobItem(BaseModel):
    """Pending-flare job payload exported for Stage-3 AI scoring."""

    id: str
    company_id: str
    external_id: str
    title: str
    location_raw: str
    locations: list[str]
    team: str | None = None
    url: str
    posted_date: str | None = None
    description_text: str | None = None
    matched_territory: str | None = None
    min_base_floor: int | None = None
    floor_currency: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_raw: str | None = None
    salary_status: str
    pre_score: int
    matched_keywords: list[str] = Field(default_factory=list)


class PendingBatchResponse(BaseModel):
    """Batch of pending_flare jobs ordered by pre_score descending."""

    count: int
    items: list[PendingBatchJobItem]


class WorkAuthorization(BaseModel):
    """Candidate work authorization, citizenship, and clearance status."""

    us_citizen: bool = False
    canadian_citizen: bool = False
    us_work_authorized: bool = False
    canada_work_authorized: bool = False
    requires_sponsorship: bool = False
    has_security_clearance: bool = False
    security_clearances: list[str] = Field(default_factory=list)
    itar_eligible: bool = False
    notes: str | None = None


class RoleArchetype(BaseModel):
    """Target candidate role archetype for fit alignment."""

    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    target_titles: list[str] = Field(default_factory=list)
    key_strengths: list[str] = Field(default_factory=list)
    priority: int = Field(default=100, ge=0)


class NonExperienceGuardrail(BaseModel):
    """Explicit skill or qualification the candidate does NOT hold."""

    skill: str = Field(..., min_length=1, max_length=255)
    keywords: list[str] = Field(default_factory=list)
    reason: str | None = None
    require_mandatory_context: bool = True

    @model_validator(mode="after")
    def _default_keywords(self) -> NonExperienceGuardrail:
        cleaned = [kw.strip() for kw in self.keywords if kw and kw.strip()]
        self.keywords = cleaned if cleaned else [self.skill.strip()]
        return self


class ExperienceHighlight(BaseModel):
    """Sanitized candidate experience highlight without personal contact PII."""

    organization: str | None = None
    role: str = Field(..., min_length=1, max_length=255)
    period: str | None = None
    highlights: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)


class DossierUpsertRequest(BaseModel):
    """Create or replace the active user's structured Dossier."""

    headline: str | None = Field(default=None, max_length=255)
    summary: str | None = None
    work_authorization: WorkAuthorization = Field(default_factory=WorkAuthorization)
    role_archetypes: list[RoleArchetype] = Field(default_factory=list)
    verified_skills: list[str] = Field(default_factory=list)
    experience_highlights: list[ExperienceHighlight] = Field(default_factory=list)
    non_experience_guardrails: list[NonExperienceGuardrail] = Field(default_factory=list)


class DossierYamlImportRequest(BaseModel):
    """Runtime YAML payload (e.g., master_experience.yaml) to import into a Dossier."""

    yaml_content: str = Field(..., min_length=1)


class DossierResponse(BaseModel):
    """Persisted user-scoped candidate Dossier."""

    id: str
    user_id: str
    headline: str | None = None
    summary: str | None = None
    work_authorization: WorkAuthorization
    role_archetypes: list[RoleArchetype]
    verified_skills: list[str]
    experience_highlights: list[ExperienceHighlight]
    non_experience_guardrails: list[NonExperienceGuardrail]
    source_format: str
    created_at: datetime
    updated_at: datetime
