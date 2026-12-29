"""Pydantic v2 request and response schemas for the Outwall REST API."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from outwall.connectors import (
    CONNECTOR_REGISTRY,
    WorkplaceType,
    supported_connector_types,
)


class HealthResponse(BaseModel):
    """Service and database health status."""

    status: str
    database: str
    default_user_id: str
    worker_status: str = "idle"
    scheduler_status: str = "idle"


def assert_no_serpapi_secret_in_config(
    connector_type: str | None, config: dict[str, Any] | None
) -> None:
    """Reject api_key inside connector_config_json for serpapi_google_jobs."""
    if connector_type == "serpapi_google_jobs" and isinstance(config, dict):
        if any(str(k).strip().lower() == "api_key" for k in config):
            raise ValueError(
                "Do not store 'api_key' in connector_config_json for "
                "serpapi_google_jobs. Set OUTWALL_SERPAPI_API_KEY in .env instead."
            )


class CompanyCreate(BaseModel):
    """Request payload to register a tracked ATS company portal."""

    id: str = Field(..., min_length=1, max_length=128, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(..., min_length=1, max_length=255)
    connector_type: str = Field(..., min_length=1, max_length=64)
    connector_config_json: dict[str, Any] = Field(default_factory=dict)
    broad_portal: bool = False
    requires_leetcode: bool = False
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

    @model_validator(mode="after")
    def validate_no_secret_in_config(self) -> CompanyCreate:
        assert_no_serpapi_secret_in_config(
            self.connector_type, self.connector_config_json
        )
        return self


class CompanyUpdate(BaseModel):
    """Request payload to update an existing tracked company."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    connector_type: str | None = Field(default=None, min_length=1, max_length=64)
    connector_config_json: dict[str, Any] | None = None
    broad_portal: bool | None = None
    requires_leetcode: bool | None = None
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

    @model_validator(mode="after")
    def validate_no_secret_in_config(self) -> CompanyUpdate:
        assert_no_serpapi_secret_in_config(
            self.connector_type, self.connector_config_json
        )
        return self


class CompanyResponse(BaseModel):
    """Tracked company representation."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    connector_type: str
    connector_config_json: dict[str, Any]
    broad_portal: bool
    requires_leetcode: bool = False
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


class CompanyTestRequest(BaseModel):
    """Stateless pre-save ATS connector test payload."""

    connector_type: str = Field(..., min_length=1, max_length=64)
    connector_config_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("connector_type")
    @classmethod
    def validate_connector_type(cls, value: str) -> str:
        if value not in CONNECTOR_REGISTRY:
            supported = ", ".join(supported_connector_types())
            raise ValueError(
                f"Unsupported connector_type '{value}'. Supported types: {supported}"
            )
        return value

    @model_validator(mode="after")
    def validate_no_secret_in_config(self) -> CompanyTestRequest:
        assert_no_serpapi_secret_in_config(
            self.connector_type, self.connector_config_json
        )
        return self


class CompanyTestResponse(BaseModel):
    """Stateless pre-save ATS connector test result."""

    ok: bool
    sample_count: int = 0
    note: str = ""
    error: str | None = None


class CompanyUrlParseRequest(BaseModel):
    """Request payload containing a career portal URL to parse."""

    url: str = Field(..., min_length=1, max_length=2048)


class CompanyUrlParseResponse(BaseModel):
    """Pre-filled company draft parsed from a public ATS career URL."""

    id: str = Field(..., min_length=1, max_length=128, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(..., min_length=1, max_length=255)
    connector_type: str = Field(..., min_length=1, max_length=64)
    connector_config_json: dict[str, Any] = Field(default_factory=dict)
    broad_portal: bool = False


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
    remote_only: bool = False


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
    remote_only: bool = False


class ExpeditionCreateRequest(BaseModel):
    """Parameters to trigger an ingestion and Stage-2 filtering expedition."""

    company_ids: list[str] | None = None
    max_batch: int = Field(default=50, ge=1, le=500)
    auto_score: bool = True


class ExpeditionStats(BaseModel):
    """Funnel telemetry counters and per-company errors for an expedition."""

    raw_fetched: int = 0
    new_unseen: int = 0
    territory_matched: int = 0
    passed_pre_filter: int = 0
    salary_rejected: int = 0
    ready_for_flare: int = 0
    queued_for_scoring: int = 0
    errors: dict[str, str] = Field(default_factory=dict)


class ExpeditionResponse(BaseModel):
    """Persisted expedition record with funnel telemetry."""

    id: str
    triggered_by_user_id: str | None = None
    started_at: datetime
    finished_at: datetime | None = None
    status: str
    trigger_source: str = "manual"
    company_ids: list[str]
    stats: ExpeditionStats
    raw_fetched: int
    new_unseen: int
    territory_matched: int
    passed_pre_filter: int
    salary_rejected: int
    ready_for_flare: int
    queued_for_scoring: int = 0
    errors: dict[str, str]
    scoring: dict[str, Any] | None = None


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
    posted_at: datetime | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_raw: str | None = None
    workplace_type: WorkplaceType | None = None
    requires_leetcode: bool = False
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
    landing_odds: str | None = None
    scoring_provider: str | None = None
    scoring_model: str | None = None
    scored_at: datetime | None = None
    status_updated_at: datetime | None = None
    tailored_resume_count: int = 0
    applied_tailor_session_id: str | None = None
    updated_at: datetime

    @field_serializer("posted_at", when_used="json")
    def _serialize_posted_at(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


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
    notes: str | None = None


class JobListResponse(BaseModel):
    """Paginated job listing response."""

    total: int
    limit: int
    offset: int
    items: list[JobSummaryResponse]


class BulkDismissResponse(BaseModel):
    """Result of dismissing every scored job matching a filter scope."""

    dismissed: int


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
    workplace_type: WorkplaceType | None = None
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


def _slugify_archetype_key(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")
    return slug[:128] or "archetype"


class RoleArchetype(BaseModel):
    """Target candidate role archetype for fit alignment."""

    key: str | None = Field(default=None, max_length=128)
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    base_file: str | None = Field(default=None, max_length=512)
    target_titles: list[str] = Field(default_factory=list)
    key_strengths: list[str] = Field(default_factory=list)
    priority_bullets: list[str] = Field(default_factory=list)
    priority: int = Field(default=100, ge=0)

    @model_validator(mode="after")
    def _default_key(self) -> RoleArchetype:
        if not self.key or not self.key.strip():
            self.key = _slugify_archetype_key(self.name)
        else:
            self.key = self.key.strip()
        return self


class SkillCategory(BaseModel):
    """Categorized list of verified skills."""

    category: str = Field(..., min_length=1, max_length=128)
    items: list[str] = Field(default_factory=list)


class NonExperienceGuardrail(BaseModel):
    """Explicit skill or qualification the candidate does NOT hold (do not claim / ask again)."""

    skill: str = Field(..., min_length=1, max_length=2000)
    keywords: list[str] = Field(default_factory=list)
    reason: str | None = None
    require_mandatory_context: bool = True
    do_not_claim: bool = True
    do_not_ask_again: bool = True
    added_at: datetime | None = None

    @model_validator(mode="after")
    def _default_keywords(self) -> NonExperienceGuardrail:
        cleaned = [kw.strip() for kw in self.keywords if kw and kw.strip()]
        self.keywords = cleaned if cleaned else [self.skill.strip()]
        return self


class EducationEntry(BaseModel):
    """Sanitized candidate education entry without personal contact PII."""

    degree: str = Field(..., min_length=1, max_length=255)
    institution: str = Field(..., min_length=1, max_length=255)
    location: str | None = Field(default=None, max_length=128)
    period: str | None = Field(default=None, max_length=128)
    thesis: str | None = Field(default=None, max_length=1000)
    thesis_l1: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _derive_thesis_from_note(self) -> EducationEntry:
        if not self.thesis and self.note:
            match = re.match(r"^\s*thesis\s*:\s*(.+)$", self.note, re.IGNORECASE)
            if match:
                self.thesis = match.group(1).strip()[:1000]
        return self


class ExperienceBullet(BaseModel):
    """Structured experience bullet with original per-archetype prose variants."""

    id: str | None = Field(default=None, max_length=128)
    tags: list[str] = Field(default_factory=list)
    facts: list[str] = Field(default_factory=list)
    variants: dict[str, str] = Field(default_factory=dict)


class ExperienceHighlight(BaseModel):
    """Sanitized candidate experience highlight without personal contact PII."""

    organization: str | None = None
    role: str = Field(..., min_length=1, max_length=255)
    location: str | None = Field(default=None, max_length=128)
    period: str | None = None
    title_variants: dict[str, str] = Field(default_factory=dict)
    highlights: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    id: str | None = Field(default=None, max_length=128)
    bullets: list[ExperienceBullet] = Field(default_factory=list)


class PublicationRecord(BaseModel):
    """Structured publication entry preserving citation and author list."""

    citation: str = Field(..., min_length=1, max_length=2000)
    authors: str | None = Field(default=None, max_length=1000)


class AcademicRole(BaseModel):
    """Optional academic role entry (research or teaching assistantship)."""

    id: str | None = Field(default=None, max_length=128)
    title: str = Field(..., min_length=1, max_length=255)
    company: str | None = Field(default=None, max_length=255)
    location: str | None = Field(default=None, max_length=128)
    dates: str | None = Field(default=None, max_length=128)
    bullets: list[str] = Field(default_factory=list)


class OptionalAcademicExperience(BaseModel):
    """Optional academic experience section kept separate from core experience."""

    include_by_default: bool = False
    roles: list[AcademicRole] = Field(default_factory=list)


class VerifiedFact(BaseModel):
    """Appendable user-verified experience bullet, metric, or factual detail."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    category: str = Field(default="general", min_length=1, max_length=128)
    statement: str = Field(..., min_length=1, max_length=2000)
    tags: list[str] = Field(default_factory=list)
    source: str = Field(default="manual", min_length=1, max_length=64)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DossierUpsertRequest(BaseModel):
    """Create or replace the active user's structured Dossier."""

    headline: str | None = Field(default=None, max_length=255)
    summary: str | None = None
    work_authorization: WorkAuthorization = Field(default_factory=WorkAuthorization)
    role_archetypes: list[RoleArchetype] = Field(default_factory=list)
    skills: list[SkillCategory] = Field(default_factory=list)
    verified_skills: list[str] = Field(default_factory=list)
    experience_highlights: list[ExperienceHighlight] = Field(default_factory=list)
    verified_facts: list[VerifiedFact] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    publications: list[str] = Field(default_factory=list)
    publication_records: list[PublicationRecord] = Field(default_factory=list)
    optional_academic_experience: OptionalAcademicExperience = Field(
        default_factory=OptionalAcademicExperience
    )
    non_experience_guardrails: list[NonExperienceGuardrail] = Field(default_factory=list)
    years_of_experience: float | None = Field(default=None, ge=0.0, le=60.0)
    yoe_green_max_overage: int = Field(default=2, ge=0, le=20)
    yoe_amber_max_overage: int = Field(default=4, ge=0, le=30)

    @model_validator(mode="after")
    def _validate_yoe_overages(self) -> DossierUpsertRequest:
        if self.yoe_amber_max_overage < self.yoe_green_max_overage:
            raise ValueError(
                "yoe_amber_max_overage must be greater than or equal to yoe_green_max_overage."
            )
        return self


class DossierAppendRequest(BaseModel):
    """Incrementally append skills, guardrails, verified facts, or experience bullets."""

    skills: list[SkillCategory] = Field(default_factory=list)
    non_experience_guardrails: list[NonExperienceGuardrail] = Field(default_factory=list)
    verified_facts: list[VerifiedFact] = Field(default_factory=list)
    experience_highlights: list[ExperienceHighlight] = Field(default_factory=list)

    @model_validator(mode="after")
    def _require_non_empty_append(self) -> DossierAppendRequest:
        if (
            not self.skills
            and not self.non_experience_guardrails
            and not self.verified_facts
            and not self.experience_highlights
        ):
            raise ValueError(
                "Provide at least one item in skills, non_experience_guardrails, "
                "verified_facts, or experience_highlights."
            )
        return self


class DossierYamlImportRequest(BaseModel):
    """Runtime YAML payload (e.g., master_experience.yaml) to import into a Dossier."""

    yaml_content: str = Field(..., min_length=1)


class DossierYamlExportResponse(BaseModel):
    """Exported master_experience.yaml payload for the active user's Dossier."""

    filename: str
    yaml_content: str


class DossierResponse(BaseModel):
    """Persisted user-scoped candidate Dossier."""

    id: str
    user_id: str
    headline: str | None = None
    summary: str | None = None
    work_authorization: WorkAuthorization
    role_archetypes: list[RoleArchetype]
    skills: list[SkillCategory] = Field(default_factory=list)
    verified_skills: list[str]
    experience_highlights: list[ExperienceHighlight]
    verified_facts: list[VerifiedFact] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    publications: list[str] = Field(default_factory=list)
    publication_records: list[PublicationRecord] = Field(default_factory=list)
    optional_academic_experience: OptionalAcademicExperience = Field(
        default_factory=OptionalAcademicExperience
    )
    non_experience_guardrails: list[NonExperienceGuardrail]
    years_of_experience: float | None = None
    yoe_green_max_overage: int = 2
    yoe_amber_max_overage: int = 4
    effective_years_of_experience: int | None = None
    source_format: str
    created_at: datetime
    updated_at: datetime


FlareVerdict = Literal["green", "amber", "red"]
LandingOdds = Literal["High", "Stretch", "Skip"]
ScorerProviderName = Literal["gemini", "openai", "anthropic", "ollama", "manual_batch"]
ManualTriageStatus = Literal["saved", "applied", "dismissed"]


class FlareScoreOutput(BaseModel):
    """Strict Pydantic structured output enforced on every job evaluation."""

    score: int = Field(..., ge=0, le=100)
    flare: FlareVerdict
    landing_odds: LandingOdds
    best_archetype: str = Field(..., min_length=1, max_length=255)
    dealbreakers: list[str] = Field(default_factory=list)
    why_fit: str = Field(..., min_length=1)
    main_gap: str = Field(..., min_length=1)
    resume_angle: str = Field(..., min_length=1)

    @field_validator("best_archetype", "why_fit", "main_gap", "resume_angle")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank.")
        return stripped


class ChunkScoreItem(FlareScoreOutput):
    """Single job score item returned inside an LLM chunk response."""

    job_id: str = Field(..., min_length=1)


class ChunkScorePayload(BaseModel):
    """Structured batch response returned by LLM scorer providers."""

    results: list[ChunkScoreItem]


class ExpeditionScoreRequest(BaseModel):
    """Parameters to trigger Stage-3 Flare scoring for an expedition."""

    provider: ScorerProviderName | None = None
    model: str | None = Field(default=None, min_length=1, max_length=128)
    chunk_size: int | None = Field(default=None, ge=1, le=25)
    max_jobs: int = Field(default=25, ge=1, le=100)
    job_ids: list[str] | None = None


class ScoredJobResultItem(FlareScoreOutput):
    """Per-job outcome summary returned from expedition scoring."""

    job_id: str
    title: str
    hard_rule_triggered: bool = False
    hard_rule_reasons: list[str] = Field(default_factory=list)


class ExpeditionScoreResponse(BaseModel):
    """Summary of a Stage-3 expedition scoring run or manual-batch handoff."""

    expedition_id: str
    provider: ScorerProviderName
    model: str
    status: Literal["completed", "partial", "awaiting_manual_scores"]
    attempted: int = 0
    scored: int = 0
    failed: int = 0
    green: int = 0
    amber: int = 0
    red: int = 0
    hard_rule_overrides: int = 0
    chunks_processed: int = 0
    pending_job_ids: list[str] = Field(default_factory=list)
    errors: dict[str, str] = Field(default_factory=dict)
    results: list[ScoredJobResultItem] = Field(default_factory=list)


class JobScoreItem(FlareScoreOutput):
    """Single job evaluation submitted via manual or external-agent batch ingest."""

    job_id: str = Field(..., min_length=1)


class BatchScoreIngestRequest(BaseModel):
    """Batch score ingestion payload for manual or agent scoring workflows."""

    provider: str = Field(default="manual_batch", min_length=1, max_length=32)
    model: str = Field(default="manual", min_length=1, max_length=128)
    scores: list[JobScoreItem] = Field(..., min_length=1)


class BatchScoreIngestResponse(BaseModel):
    """Summary of ingested manual/agent scores and hard-rule enforcement."""

    ingested: int
    hard_rule_overrides: int
    not_found_job_ids: list[str] = Field(default_factory=list)
    results: list[ScoredJobResultItem] = Field(default_factory=list)


class JobStatusUpdateRequest(BaseModel):
    """User triage status, notes, and/or applied tailored resume link update payload."""

    triage_status: ManualTriageStatus | None = None
    notes: str | None = Field(default=None, max_length=5000)
    applied_tailor_session_id: str | None = Field(default=None, min_length=1, max_length=36)

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> JobStatusUpdateRequest:
        if (
            "triage_status" not in self.model_fields_set
            and "notes" not in self.model_fields_set
            and "applied_tailor_session_id" not in self.model_fields_set
        ):
            raise ValueError(
                "Provide at least one of 'triage_status', 'notes', or 'applied_tailor_session_id'."
            )
        if "triage_status" in self.model_fields_set and self.triage_status is None:
            raise ValueError("'triage_status' cannot be null when provided.")
        return self


TailorSessionStatus = Literal["awaiting_gap_answers", "generating", "completed", "failed"]
GapDisposition = Literal["confirmed", "adjacent", "none"]


class CandidateHeaderInput(BaseModel):
    """Local-only candidate header fields injected at PDF render time (never sent to LLM)."""

    full_name: str | None = Field(default=None, max_length=128)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    location: str | None = Field(default=None, max_length=128)
    linkedin: str | None = Field(default=None, max_length=255)
    github: str | None = Field(default=None, max_length=255)
    website: str | None = Field(default=None, max_length=255)
    work_authorization: str | None = Field(default=None, max_length=255)
    work_authorization_long: str | None = Field(default=None, max_length=500)

    @field_validator(
        "full_name",
        "email",
        "phone",
        "location",
        "linkedin",
        "github",
        "website",
        "work_authorization",
        "work_authorization_long",
        mode="before",
    )
    @classmethod
    def _strip_optional(cls, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None


class TailorGapQuestion(BaseModel):
    """Single JD gap question extracted against the candidate's Dossier."""

    id: str = Field(..., min_length=1, max_length=64)
    skill: str = Field(..., min_length=1, max_length=128)
    importance: Literal["high", "medium", "low"] = "high"
    jd_context: str = Field(..., min_length=1, max_length=500)
    question: str = Field(..., min_length=1, max_length=500)


class TailorGapAnswerInput(BaseModel):
    """User disposition for one extracted JD gap question."""

    question_id: str = Field(..., min_length=1, max_length=64)
    status: GapDisposition
    user_context: str | None = Field(default=None, max_length=500)
    save_to_dossier: bool = False
    remember_non_experience: bool = False

    @field_validator("user_context", mode="before")
    @classmethod
    def _strip_context(cls, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None


class TailorGapAnswerRecord(TailorGapAnswerInput):
    """Persisted user answer annotated with the gap skill name."""

    skill: str = Field(..., min_length=1, max_length=128)


class TailoredSkillGroup(BaseModel):
    """Categorized skills block rendered on the tailored 1-page resume."""

    category: str = Field(..., min_length=1, max_length=128)
    items: list[str] = Field(default_factory=list)


class TailoredExperienceSection(BaseModel):
    """Single role entry rendered on the tailored 1-page resume."""

    organization: str | None = Field(default=None, max_length=255)
    role: str = Field(..., min_length=1, max_length=255)
    location: str | None = Field(default=None, max_length=128)
    period: str | None = Field(default=None, max_length=128)
    bullets: list[str] = Field(default_factory=list)


class TailoredResumeContent(BaseModel):
    """Structured truthful resume payload passed to the Typst 1-page compiler."""

    headline: str = Field(..., min_length=1, max_length=255)
    summary: str = Field(..., min_length=1, max_length=1200)
    skill_groups: list[TailoredSkillGroup] = Field(default_factory=list)
    experience_sections: list[TailoredExperienceSection] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    publications: list[str] = Field(default_factory=list)
    education_lines: list[str] = Field(default_factory=list)


class GapTalkingPoint(BaseModel):
    """Truthful interview framing for an adjacent or unaddressed JD gap."""

    skill: str = Field(..., min_length=1, max_length=128)
    disposition: Literal["adjacent", "none", "gap"]
    talking_point: str = Field(..., min_length=1, max_length=1000)


class InterviewPrepNotes(BaseModel):
    """Interview preparation keywords and gap talking points."""

    matched_keywords: list[str] = Field(default_factory=list)
    gap_talking_points: list[GapTalkingPoint] = Field(default_factory=list)


class TailorSessionCreateRequest(BaseModel):
    """Optional parameters when starting a resume tailoring session for a job."""

    provider: ScorerProviderName | None = None
    model: str | None = Field(default=None, min_length=1, max_length=128)
    candidate_header: CandidateHeaderInput | None = None


class TailorSessionConfirmRequest(BaseModel):
    """Gap confirmation answers triggering Dossier learning and 1-page PDF generation."""

    answers: list[TailorGapAnswerInput] = Field(default_factory=list)
    candidate_header: CandidateHeaderInput | None = None


class TailorSessionResponse(BaseModel):
    """Full resume tailoring session state, metadata, and interview prep notes."""

    id: str
    user_id: str
    job_id: str
    status: TailorSessionStatus
    provider: str
    model: str
    gap_questions: list[TailorGapQuestion] = Field(default_factory=list)
    gap_answers: list[TailorGapAnswerRecord] = Field(default_factory=list)
    tailored_content: TailoredResumeContent | None = None
    interview_prep: InterviewPrepNotes | None = None
    pdf_filename: str | None = None
    pdf_ready: bool = False
    page_count: int | None = None
    compile_attempts: int = 0
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Slice 5: Background Scoring Queue, Schedule & Digest Notifications
# ---------------------------------------------------------------------------


class FallbackTargetStatus(BaseModel):
    """Non-secret status for a configured provider/model fallback target."""

    provider: str
    model: str
    configured: bool
    reason: str | None = None


class ScoringQueueStatusResponse(BaseModel):
    """Live background scoring queue and worker telemetry."""

    user_id: str
    status: str
    paused: bool
    queued_count: int
    in_flight_count: int
    completed_count: int
    failed_count: int
    pending_flare_backlog: int
    completed_in_run: int
    failed_in_run: int
    active_provider: str | None = None
    active_model: str | None = None
    fallback_index: int = 0
    fallback_chain: list[FallbackTargetStatus] = Field(default_factory=list)
    scoring_rpm: int
    cooldown_until: datetime | None = None
    consecutive_failures: int = 0
    last_error: str | None = None
    last_activity_at: datetime | None = None
    updated_at: datetime | None = None


class ScoreAllResponse(BaseModel):
    """202 Accepted response for non-blocking pending backlog scoring."""

    status: str = "accepted"
    enqueued_count: int
    total_pending_backlog: int
    queue: ScoringQueueStatusResponse


class ScoringQueueResumeRequest(BaseModel):
    """Optional parameters when resuming the background scoring worker."""

    reset_cooldown: bool = False


class ScoringQueueRetryResponse(BaseModel):
    """Result of re-queuing failed scoring items."""

    retried_count: int
    queue: ScoringQueueStatusResponse


class NotificationChannelsStatus(BaseModel):
    """Non-secret configuration status of .env notification adapters."""

    webhook_configured: bool = False
    ntfy_configured: bool = False
    email_configured: bool = False


class ScheduleUpdateRequest(BaseModel):
    """Request payload to update the user's recurring expedition schedule."""

    enabled: bool
    cron_expression: str = Field(..., min_length=9, max_length=64)
    timezone: str = Field(..., min_length=1, max_length=64)
    company_ids: list[str] | None = None
    max_batch: int = Field(default=50, ge=1, le=500)
    auto_score: bool = True
    notify_enabled: bool = True
    notify_min_flare: Literal["green", "amber"] = "green"


class ScheduleResponse(BaseModel):
    """Persisted recurring expedition schedule and channel status."""

    id: str
    user_id: str
    enabled: bool
    cron_expression: str
    timezone: str
    company_ids: list[str] | None = None
    max_batch: int
    auto_score: bool
    notify_enabled: bool
    notify_min_flare: Literal["green", "amber"]
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    last_expedition_id: str | None = None
    last_status: str | None = None
    last_error: str | None = None
    running_lock_active: bool = False
    notification_channels: NotificationChannelsStatus
    updated_at: datetime


class NotificationChannelResult(BaseModel):
    """Per-channel delivery attempt result."""

    channel: Literal["webhook", "ntfy", "email"]
    ok: bool
    detail: str = ""
    error: str | None = None


class TestNotificationResponse(BaseModel):
    """Summary of synthetic test notification delivery across configured channels."""

    configured_count: int
    sent_count: int
    results: list[NotificationChannelResult] = Field(default_factory=list)
