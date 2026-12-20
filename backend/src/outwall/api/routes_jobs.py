"""Job query and Stage-3 pending-batch export endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from outwall.api.deps import get_current_user_id, get_db
from outwall.config import get_settings
from outwall.models import Job, TailorSession, Territory, UserJobState
from outwall.schemas import (
    BatchScoreIngestRequest,
    BatchScoreIngestResponse,
    JobDetailResponse,
    JobListResponse,
    JobStatusUpdateRequest,
    JobSummaryResponse,
    PendingBatchJobItem,
    PendingBatchResponse,
)
from outwall.services.scoring import ingest_batch_scores, update_job_status

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


def _to_summary(
    job: Job,
    state: UserJobState,
    territory: Territory | None,
    *,
    tailored_resume_count: int = 0,
) -> JobSummaryResponse:
    return JobSummaryResponse(
        id=job.id,
        company_id=job.company_id,
        external_id=job.external_id,
        title=job.title,
        location_raw=job.location_raw,
        locations=list(job.locations_json or []),
        team=job.team,
        url=job.url,
        posted_date=job.posted_date,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        salary_raw=job.salary_raw,
        workplace_type=job.workplace_type,
        first_seen_at=job.first_seen_at,
        last_seen_at=job.last_seen_at,
        matched_territory_id=state.matched_territory_id,
        matched_territory=territory.slug if territory else None,
        matched_territories=list(state.matched_territories_json or []),
        pre_score=state.pre_score,
        matched_keywords=list(state.matched_keywords_json or []),
        salary_status=state.salary_status,
        triage_status=state.triage_status,
        filter_reason=state.filter_reason,
        flare=state.flare,
        ai_score=state.ai_score,
        landing_odds=state.landing_odds,
        scoring_provider=state.scoring_provider,
        scoring_model=state.scoring_model,
        scored_at=state.scored_at,
        status_updated_at=state.status_updated_at,
        tailored_resume_count=tailored_resume_count,
        applied_tailor_session_id=state.applied_tailor_session_id,
        updated_at=state.updated_at,
    )


def _to_detail(
    job: Job,
    state: UserJobState,
    territory: Territory | None,
    *,
    tailored_resume_count: int = 0,
) -> JobDetailResponse:
    summary = _to_summary(
        job,
        state,
        territory,
        tailored_resume_count=tailored_resume_count,
    )
    return JobDetailResponse(
        **summary.model_dump(),
        description_text=job.description_text,
        min_base_floor=territory.min_base_salary if territory else None,
        floor_currency=territory.currency if territory else None,
        best_archetype=state.best_archetype,
        dealbreakers=list(state.dealbreakers_json or []),
        why_fit=state.why_fit,
        main_gap=state.main_gap,
        resume_angle=state.resume_angle,
        notes=state.notes,
    )


def _tailor_counts_for_jobs(
    db: Session, *, user_id: str, job_ids: list[str]
) -> dict[str, int]:
    if not job_ids:
        return {}
    rows = db.execute(
        select(TailorSession.job_id, func.count(TailorSession.id))
        .where(
            TailorSession.user_id == user_id,
            TailorSession.job_id.in_(job_ids),
            TailorSession.status == "completed",
        )
        .group_by(TailorSession.job_id)
    ).all()
    return {job_id: int(count) for job_id, count in rows}


@router.get("/pending-batch", response_model=PendingBatchResponse)
def get_pending_batch(
    limit: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> PendingBatchResponse:
    """Export Stage-2 survivors in pending_flare state ordered by pre_score descending."""
    stmt = (
        select(Job, UserJobState, Territory)
        .join(UserJobState, UserJobState.job_id == Job.id)
        .outerjoin(Territory, Territory.id == UserJobState.matched_territory_id)
        .where(
            UserJobState.user_id == user_id,
            UserJobState.triage_status == "pending_flare",
        )
        .order_by(UserJobState.pre_score.desc(), Job.last_seen_at.desc())
        .limit(limit)
    )
    rows = db.execute(stmt).all()
    items = [
        PendingBatchJobItem(
            id=job.id,
            company_id=job.company_id,
            external_id=job.external_id,
            title=job.title,
            location_raw=job.location_raw,
            locations=list(job.locations_json or []),
            team=job.team,
            url=job.url,
            posted_date=job.posted_date,
            description_text=job.description_text,
            matched_territory=territory.slug if territory else None,
            min_base_floor=territory.min_base_salary if territory else None,
            floor_currency=territory.currency if territory else None,
            salary_min=job.salary_min,
            salary_max=job.salary_max,
            salary_currency=job.salary_currency,
            salary_raw=job.salary_raw,
            workplace_type=job.workplace_type,
            salary_status=state.salary_status,
            pre_score=state.pre_score,
            matched_keywords=list(state.matched_keywords_json or []),
        )
        for job, state, territory in rows
    ]
    return PendingBatchResponse(count=len(items), items=items)


@router.post("/scores", response_model=BatchScoreIngestResponse)
def post_batch_scores(
    payload: BatchScoreIngestRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> BatchScoreIngestResponse:
    """Ingest manual or external-agent batch scores with hard-rule enforcement."""
    settings = get_settings()
    return ingest_batch_scores(
        db,
        user_id=user_id,
        payload=payload,
        usd_to_cad=settings.usd_to_cad,
    )


@router.get("", response_model=JobListResponse)
def list_jobs(
    triage_status: str | None = Query(default=None),
    flare: str | None = Query(default=None),
    landing_odds: str | None = Query(default=None),
    salary_status: Literal["meets_floor", "straddles_floor", "unlisted", "below_floor"]
    | None = Query(default=None),
    workplace_type: Literal["remote", "hybrid", "onsite"] | None = Query(default=None),
    company_id: str | None = Query(default=None),
    territory_id: str | None = Query(default=None),
    min_pre_score: int | None = Query(default=None, ge=0),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> JobListResponse:
    """Query ingested jobs with user triage state, filtering, and pagination."""
    base_stmt = (
        select(Job, UserJobState, Territory)
        .join(UserJobState, UserJobState.job_id == Job.id)
        .outerjoin(Territory, Territory.id == UserJobState.matched_territory_id)
        .where(UserJobState.user_id == user_id)
    )

    if triage_status is not None:
        base_stmt = base_stmt.where(UserJobState.triage_status == triage_status)
    if flare is not None:
        base_stmt = base_stmt.where(UserJobState.flare == flare)
    if landing_odds is not None:
        base_stmt = base_stmt.where(UserJobState.landing_odds == landing_odds)
    if salary_status is not None:
        base_stmt = base_stmt.where(UserJobState.salary_status == salary_status)
    if workplace_type is not None:
        base_stmt = base_stmt.where(Job.workplace_type == workplace_type)
    if company_id is not None:
        base_stmt = base_stmt.where(Job.company_id == company_id)
    if territory_id is not None:
        base_stmt = base_stmt.where(
            or_(
                UserJobState.matched_territory_id == territory_id,
                Territory.slug == territory_id,
            )
        )
    if min_pre_score is not None:
        base_stmt = base_stmt.where(UserJobState.pre_score >= min_pre_score)
    if search:
        pattern = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(
                Job.title.ilike(pattern),
                Job.location_raw.ilike(pattern),
                Job.team.ilike(pattern),
                Job.description_text.ilike(pattern),
            )
        )

    count_stmt = select(func.count()).select_from(base_stmt.subquery())
    total = int(db.scalar(count_stmt) or 0)

    paged_stmt = (
        base_stmt.order_by(UserJobState.pre_score.desc(), Job.last_seen_at.desc())
        .offset(offset)
        .limit(limit)
    )
    rows = db.execute(paged_stmt).all()
    counts = _tailor_counts_for_jobs(
        db, user_id=user_id, job_ids=[job.id for job, _state, _territory in rows]
    )
    items = [
        _to_summary(
            job,
            state,
            territory,
            tailored_resume_count=counts.get(job.id, 0),
        )
        for job, state, territory in rows
    ]
    return JobListResponse(total=total, limit=limit, offset=offset, items=items)


@router.get("/{job_id}", response_model=JobDetailResponse)
def get_job(
    job_id: str,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> JobDetailResponse:
    """Fetch complete metadata and user triage state for a single job."""
    stmt = (
        select(Job, UserJobState, Territory)
        .join(UserJobState, UserJobState.job_id == Job.id)
        .outerjoin(Territory, Territory.id == UserJobState.matched_territory_id)
        .where(Job.id == job_id, UserJobState.user_id == user_id)
    )
    row = db.execute(stmt).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found.",
        )
    job, state, territory = row
    counts = _tailor_counts_for_jobs(db, user_id=user_id, job_ids=[job.id])
    return _to_detail(
        job,
        state,
        territory,
        tailored_resume_count=counts.get(job.id, 0),
    )


@router.patch("/{job_id}/status", response_model=JobDetailResponse)
def patch_job_status(
    job_id: str,
    payload: JobStatusUpdateRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> JobDetailResponse:
    """Update user triage_status, notes, and/or applied_tailor_session_id for a job."""
    try:
        job, state, territory = update_job_status(
            db,
            user_id=user_id,
            job_id=job_id,
            payload=payload,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    counts = _tailor_counts_for_jobs(db, user_id=user_id, job_ids=[job.id])
    return _to_detail(
        job,
        state,
        territory,
        tailored_resume_count=counts.get(job.id, 0),
    )
