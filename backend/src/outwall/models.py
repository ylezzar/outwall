"""SQLAlchemy 2.0 ORM models separating shared catalog from user-scoped state."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from outwall.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _uuid_str() -> str:
    return str(uuid4())


class Company(Base):
    """Shared catalog of tracked ATS company portals."""

    __tablename__ = "companies"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    connector_type: Mapped[str] = mapped_column(String(64), nullable=False)
    connector_config_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    broad_portal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requires_leetcode: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    jobs: Mapped[list["Job"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )


class Job(Base):
    """Shared catalog of deduplicated ingested job postings."""

    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("company_id", "external_id", name="uq_jobs_company_external_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    company_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    location_raw: Mapped[str] = mapped_column(Text, nullable=False, default="")
    locations_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    team: Mapped[str | None] = mapped_column(String(255), nullable=True)
    url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    posted_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    description_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    salary_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    salary_raw: Mapped[str | None] = mapped_column(String(255), nullable=True)
    workplace_type: Mapped[str | None] = mapped_column(
        String(16), nullable=True, default=None
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    company: Mapped["Company"] = relationship(back_populates="jobs")
    user_states: Mapped[list["UserJobState"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    tailor_sessions: Mapped[list["TailorSession"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class User(Base):
    """User account owning territories, evaluations, and application state."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    handle: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    territories: Mapped[list["Territory"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    job_states: Mapped[list["UserJobState"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    dossier: Mapped["Dossier | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    tailor_sessions: Mapped[list["TailorSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    scoring_queue_items: Mapped[list["ScoringQueueItem"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    scoring_worker_state: Mapped["ScoringWorkerState | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    schedule: Mapped["UserSchedule | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class Dossier(Base):
    """User-scoped structured candidate profile and hard non-experience guardrails."""

    __tablename__ = "dossiers"
    __table_args__ = (UniqueConstraint("user_id", name="uq_dossiers_user_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    headline: Mapped[str | None] = mapped_column(String(255), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    work_authorization_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    role_archetypes_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    skills_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    verified_skills_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    experience_highlights_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    verified_facts_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    education_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    publications_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    publication_records_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    optional_academic_experience_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    non_experience_guardrails_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    years_of_experience: Mapped[float | None] = mapped_column(
        Float, nullable=True, default=None
    )
    yoe_green_max_overage: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2, server_default="2"
    )
    yoe_amber_max_overage: Mapped[int] = mapped_column(
        Integer, nullable=False, default=4, server_default="4"
    )
    source_format: Mapped[str] = mapped_column(String(32), nullable=False, default="json")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    user: Mapped["User"] = relationship(back_populates="dossier")


class Expedition(Base):
    """Shared log of ingestion and deterministic filter runs."""

    __tablename__ = "expeditions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    triggered_by_user_id: Mapped[str | None] = mapped_column(
        String(128),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running")
    trigger_source: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    company_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    stats_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class Territory(Base):
    """User-scoped target region and regional minimum base salary parity floor."""

    __tablename__ = "territories"
    __table_args__ = (
        UniqueConstraint("user_id", "slug", name="uq_territories_user_slug"),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(128), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    country: Mapped[str] = mapped_column(String(16), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    min_base_salary: Mapped[int] = mapped_column(Integer, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    patterns_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    exclude_patterns_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    ambiguous_city_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    state_abbrev: Mapped[str | None] = mapped_column(String(16), nullable=True)
    remote_only: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    user: Mapped["User"] = relationship(back_populates="territories")


class UserJobState(Base):
    """User-scoped filtering, flare scoring, and triage state per job."""

    __tablename__ = "user_job_states"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_user_job_states_user_job"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    matched_territory_id: Mapped[str | None] = mapped_column(
        String(128),
        ForeignKey("territories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    matched_territories_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    pre_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    matched_keywords_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    salary_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unlisted")
    triage_status: Mapped[str] = mapped_column(String(32), nullable=False)
    filter_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    flare: Mapped[str | None] = mapped_column(String(16), nullable=True)
    ai_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    landing_odds: Mapped[str | None] = mapped_column(String(16), nullable=True)
    best_archetype: Mapped[str | None] = mapped_column(String(255), nullable=True)
    dealbreakers_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    why_fit: Mapped[str | None] = mapped_column(Text, nullable=True)
    main_gap: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_angle: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    scoring_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    scoring_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    scored_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    status_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_expedition_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("expeditions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    applied_tailor_session_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("tailor_sessions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    user: Mapped["User"] = relationship(back_populates="job_states")
    job: Mapped["Job"] = relationship(back_populates="user_states")
    matched_territory: Mapped["Territory | None"] = relationship()


class TailorSession(Base):
    """User-scoped resume tailoring session, gap Q&A, Typst PDF metadata, and interview prep."""

    __tablename__ = "tailor_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="awaiting_gap_answers"
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    gap_questions_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    gap_answers_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    tailored_content_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )
    interview_prep_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )
    pdf_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    typst_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    pdf_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    compile_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    user: Mapped["User"] = relationship(back_populates="tailor_sessions")
    job: Mapped["Job"] = relationship(back_populates="tailor_sessions")


class WorkerLease(Base):
    """Shared single-flight lease coordination across worker processes."""

    __tablename__ = "worker_leases"

    lease_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    heartbeat_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class ScoringQueueItem(Base):
    """User-scoped durable async Flare scoring queue entry."""

    __tablename__ = "scoring_queue_items"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_scoring_queue_user_job"),
        Index(
            "ix_scoring_queue_claim",
            "status",
            "next_attempt_at",
            "priority_score",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    expedition_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("expeditions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    priority_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    locked_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    user: Mapped["User"] = relationship(back_populates="scoring_queue_items")
    job: Mapped["Job"] = relationship()


class ScoringWorkerState(Base):
    """Per-user background scoring worker status, pause flag, and cooldown state."""

    __tablename__ = "scoring_worker_state"

    user_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    paused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="idle")
    active_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    active_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    fallback_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cooldown_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_in_run: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_in_run: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_activity_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    user: Mapped["User"] = relationship(back_populates="scoring_worker_state")


class UserSchedule(Base):
    """Per-user recurring expedition cron schedule and overlap lock."""

    __tablename__ = "user_schedules"
    __table_args__ = (UniqueConstraint("user_id", name="uq_user_schedules_user_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cron_expression: Mapped[str] = mapped_column(
        String(64), nullable=False, default="0 8 * * *"
    )
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="America/Toronto"
    )
    company_ids_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    max_batch: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    auto_score: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_min_flare: Mapped[str] = mapped_column(
        String(16), nullable=False, default="green"
    )
    next_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_expedition_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("expeditions.id", ondelete="SET NULL"),
        nullable=True,
    )
    last_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    running_lock_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    running_lock_acquired_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    user: Mapped["User"] = relationship(back_populates="schedule")
