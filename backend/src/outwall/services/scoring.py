"""Stage-3 Flare scoring orchestration, retry/backoff, batch ingest, and triage status."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.config import Settings
from outwall.models import Dossier, Expedition, Job, TailorSession, Territory, UserJobState
from outwall.schemas import (
    BatchScoreIngestRequest,
    BatchScoreIngestResponse,
    EducationEntry,
    ExpeditionScoreResponse,
    ExperienceHighlight,
    FlareScoreOutput,
    JobStatusUpdateRequest,
    NonExperienceGuardrail,
    RoleArchetype,
    ScoredJobResultItem,
    ScorerProviderName,
    SkillCategory,
    VerifiedFact,
    WorkAuthorization,
)
from outwall.scoring.base import (
    ScorerConfigError,
    ScorerError,
    ScorerTransientError,
    ScorerValidationError,
    ScoringDossierInput,
    ScoringJobInput,
)
from outwall.scoring.hard_rules import apply_hard_rules
from outwall.scoring.providers import get_scorer
from outwall.services.dossier import get_dossier
from outwall.services.experience import compute_effective_yoe

_PRESERVED_MANUAL_STATUSES = frozenset({"saved", "applied", "dismissed"})


def _dossier_to_scoring_input(
    dossier: Dossier | None,
) -> tuple[ScoringDossierInput, WorkAuthorization, list[NonExperienceGuardrail]]:
    if dossier is None:
        empty_auth = WorkAuthorization()
        return ScoringDossierInput(work_authorization=empty_auth), empty_auth, []

    work_auth = WorkAuthorization.model_validate(dossier.work_authorization_json or {})
    guardrails = [
        NonExperienceGuardrail.model_validate(item)
        for item in (dossier.non_experience_guardrails_json or [])
    ]
    experience_highlights = [
        ExperienceHighlight.model_validate(item)
        for item in (dossier.experience_highlights_json or [])
    ]
    education = [
        EducationEntry.model_validate(item) for item in (dossier.education_json or [])
    ]
    effective_yoe = compute_effective_yoe(dossier.years_of_experience, experience_highlights)
    scoring_input = ScoringDossierInput(
        headline=dossier.headline,
        summary=dossier.summary,
        work_authorization=work_auth,
        role_archetypes=[
            RoleArchetype.model_validate(item)
            for item in (dossier.role_archetypes_json or [])
        ],
        skills=[
            SkillCategory.model_validate(item) for item in (dossier.skills_json or [])
        ],
        verified_skills=list(dossier.verified_skills_json or []),
        experience_highlights=experience_highlights,
        verified_facts=[
            VerifiedFact.model_validate(item)
            for item in (dossier.verified_facts_json or [])
        ],
        education=education,
        publications=[
            str(pub).strip()
            for pub in (dossier.publications_json or [])
            if str(pub).strip()
        ],
        non_experience_guardrails=guardrails,
        effective_years_of_experience=effective_yoe,
        yoe_green_max_overage=dossier.yoe_green_max_overage,
        yoe_amber_max_overage=dossier.yoe_amber_max_overage,
    )
    return scoring_input, work_auth, guardrails


def _persist_evaluated_state(
    *,
    job: Job,
    state: UserJobState,
    territory: Territory | None,
    raw_output: FlareScoreOutput,
    work_auth: WorkAuthorization,
    guardrails: list[NonExperienceGuardrail],
    provider_name: str,
    model_name: str,
    usd_to_cad: float,
    now: datetime,
    effective_yoe: int | None = None,
    yoe_green_max_overage: int = 2,
    yoe_amber_max_overage: int = 4,
    education: list[EducationEntry] | None = None,
) -> ScoredJobResultItem:
    hard_rule = apply_hard_rules(
        raw_output,
        title=job.title,
        description_text=job.description_text,
        work_authorization=work_auth,
        non_experience_guardrails=guardrails,
        salary_status=state.salary_status,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        matched_territory_floor=territory.min_base_salary if territory else None,
        floor_currency=territory.currency if territory else None,
        usd_to_cad=usd_to_cad,
        effective_yoe=effective_yoe,
        yoe_green_max_overage=yoe_green_max_overage,
        yoe_amber_max_overage=yoe_amber_max_overage,
        education=education,
    )
    final = hard_rule.output

    state.ai_score = final.score
    state.flare = final.flare
    state.landing_odds = final.landing_odds
    state.best_archetype = final.best_archetype
    state.dealbreakers_json = list(final.dealbreakers)
    state.why_fit = final.why_fit
    state.main_gap = final.main_gap
    state.resume_angle = final.resume_angle
    state.scoring_provider = provider_name
    state.scoring_model = model_name
    state.scored_at = now
    state.updated_at = now

    if state.triage_status not in _PRESERVED_MANUAL_STATUSES:
        state.triage_status = "scored"

    return ScoredJobResultItem(
        job_id=job.id,
        title=job.title,
        score=final.score,
        flare=final.flare,
        landing_odds=final.landing_odds,
        best_archetype=final.best_archetype,
        dealbreakers=list(final.dealbreakers),
        why_fit=final.why_fit,
        main_gap=final.main_gap,
        resume_angle=final.resume_angle,
        hard_rule_triggered=hard_rule.triggered,
        hard_rule_reasons=list(hard_rule.reasons),
    )


def _select_expedition_pending_rows(
    session: Session,
    *,
    expedition: Expedition,
    user_id: str,
    max_jobs: int,
    job_ids: list[str] | None,
) -> list[tuple[Job, UserJobState, Territory | None]]:
    base_stmt = (
        select(Job, UserJobState, Territory)
        .join(UserJobState, UserJobState.job_id == Job.id)
        .outerjoin(Territory, Territory.id == UserJobState.matched_territory_id)
        .where(
            UserJobState.user_id == user_id,
            UserJobState.triage_status == "pending_flare",
        )
    )
    if job_ids is not None:
        base_stmt = base_stmt.where(Job.id.in_(job_ids))

    scoped_stmt = (
        base_stmt.where(UserJobState.last_expedition_id == expedition.id)
        .order_by(UserJobState.pre_score.desc(), Job.last_seen_at.desc())
        .limit(max_jobs)
    )
    rows = [(j, s, t) for j, s, t in session.execute(scoped_stmt).all()]
    if rows or not expedition.company_ids_json:
        return rows

    fallback_stmt = (
        base_stmt.where(
            UserJobState.last_expedition_id.is_(None),
            Job.company_id.in_(expedition.company_ids_json),
        )
        .order_by(UserJobState.pre_score.desc(), Job.last_seen_at.desc())
        .limit(max_jobs)
    )
    return [(j, s, t) for j, s, t in session.execute(fallback_stmt).all()]


def score_expedition(
    session: Session,
    *,
    expedition_id: str,
    user_id: str,
    settings: Settings,
    provider: ScorerProviderName | None = None,
    model: str | None = None,
    chunk_size: int | None = None,
    max_jobs: int = 25,
    job_ids: list[str] | None = None,
    http_client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> ExpeditionScoreResponse:
    """Score pending_flare jobs for an expedition in chunks with retry/backoff."""
    expedition = session.get(Expedition, expedition_id)
    if expedition is None:
        raise LookupError(f"Expedition '{expedition_id}' not found.")

    resolved_provider_raw = (provider or settings.scorer_provider).strip().lower()
    rows = _select_expedition_pending_rows(
        session,
        expedition=expedition,
        user_id=user_id,
        max_jobs=max_jobs,
        job_ids=job_ids,
    )

    if resolved_provider_raw == "manual_batch":
        return ExpeditionScoreResponse(
            expedition_id=expedition.id,
            provider="manual_batch",
            model=model or "manual",
            status="awaiting_manual_scores",
            attempted=len(rows),
            pending_job_ids=[job.id for job, _state, _territory in rows],
        )

    dossier = get_dossier(session, user_id)
    if dossier is None:
        raise ValueError(
            "Candidate Dossier must be configured before running automated Flare scoring."
        )

    scorer = get_scorer(
        resolved_provider_raw,
        settings,
        http_client=http_client,
        model_override=model,
    )
    dossier_input, work_auth, guardrails = _dossier_to_scoring_input(dossier)

    effective_chunk_size = max(1, min(25, chunk_size or settings.scoring_chunk_size))
    max_retries = max(0, settings.scoring_max_retries)
    backoff_base = max(0.0, settings.scoring_backoff_base_seconds)
    sleeper = sleep_fn or time.sleep

    attempted = len(rows)
    scored_count = 0
    failed_count = 0
    green_count = 0
    amber_count = 0
    red_count = 0
    hard_rule_overrides = 0
    chunks_processed = 0
    consecutive_chunk_failures = 0
    errors: dict[str, str] = {}
    results: list[ScoredJobResultItem] = []

    def _persist_summary() -> None:
        updated_stats = dict(expedition.stats_json or {})
        updated_stats["scoring"] = {
            "provider": scorer.provider_name,
            "model": scorer.model_name,
            "attempted": attempted,
            "scored": scored_count,
            "failed": failed_count,
            "green": green_count,
            "amber": amber_count,
            "red": red_count,
            "hard_rule_overrides": hard_rule_overrides,
            "chunks_processed": chunks_processed,
            "errors": dict(errors),
            "scored_at": datetime.now(UTC).isoformat(),
        }
        expedition.stats_json = updated_stats
        session.commit()

    total_chunks = (len(rows) + effective_chunk_size - 1) // effective_chunk_size
    for chunk_idx, start in enumerate(range(0, len(rows), effective_chunk_size)):
        chunk_rows = rows[start : start + effective_chunk_size]
        chunk_inputs = [
            ScoringJobInput(
                job_id=job.id,
                company_id=job.company_id,
                title=job.title,
                location_raw=job.location_raw,
                matched_territory=territory.slug if territory else None,
                min_base_floor=territory.min_base_salary if territory else None,
                floor_currency=territory.currency if territory else None,
                salary_min=job.salary_min,
                salary_max=job.salary_max,
                salary_currency=job.salary_currency,
                salary_status=state.salary_status,
                pre_score=state.pre_score,
                matched_keywords=list(state.matched_keywords_json or []),
                description_text=job.description_text,
            )
            for job, state, territory in chunk_rows
        ]

        chunk_scores: dict[str, FlareScoreOutput] | None = None
        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                chunk_scores = scorer.score_chunk(chunk_inputs, dossier_input)
                break
            except ScorerConfigError:
                raise
            except (ScorerTransientError, ScorerValidationError) as exc:
                last_error = exc
                if attempt < max_retries:
                    sleeper(backoff_base * (2**attempt))
            except ScorerError as exc:
                last_error = exc
                break

        if chunk_scores is None:
            errors[f"chunk_{chunk_idx + 1}"] = str(last_error or "Unknown scoring failure")
            failed_count += len(chunk_rows)
            consecutive_chunk_failures += 1
            if consecutive_chunk_failures >= 2 and chunk_idx + 1 < total_chunks:
                remaining_jobs = len(rows) - (start + len(chunk_rows))
                failed_count += remaining_jobs
                errors["aborted"] = (
                    "Stopped remaining chunks after consecutive provider failures; "
                    "retry once the provider recovers."
                )
                _persist_summary()
                break
            _persist_summary()
            continue

        consecutive_chunk_failures = 0
        now = datetime.now(UTC)
        for job, state, territory in chunk_rows:
            raw_output = chunk_scores[job.id]
            item = _persist_evaluated_state(
                job=job,
                state=state,
                territory=territory,
                raw_output=raw_output,
                work_auth=work_auth,
                guardrails=guardrails,
                provider_name=scorer.provider_name,
                model_name=scorer.model_name,
                usd_to_cad=settings.usd_to_cad,
                now=now,
                effective_yoe=dossier_input.effective_years_of_experience,
                yoe_green_max_overage=dossier_input.yoe_green_max_overage,
                yoe_amber_max_overage=dossier_input.yoe_amber_max_overage,
                education=dossier_input.education,
            )
            results.append(item)
            scored_count += 1
            if item.flare == "green":
                green_count += 1
            elif item.flare == "amber":
                amber_count += 1
            else:
                red_count += 1
            if item.hard_rule_triggered:
                hard_rule_overrides += 1

        chunks_processed += 1
        _persist_summary()

    _persist_summary()
    session.refresh(expedition)

    provider_typed: ScorerProviderName = scorer.provider_name  # type: ignore[assignment]
    return ExpeditionScoreResponse(
        expedition_id=expedition.id,
        provider=provider_typed,
        model=scorer.model_name,
        status="completed" if failed_count == 0 else "partial",
        attempted=attempted,
        scored=scored_count,
        failed=failed_count,
        green=green_count,
        amber=amber_count,
        red=red_count,
        hard_rule_overrides=hard_rule_overrides,
        chunks_processed=chunks_processed,
        pending_job_ids=[],
        errors=errors,
        results=results,
    )


def ingest_batch_scores(
    session: Session,
    *,
    user_id: str,
    payload: BatchScoreIngestRequest,
    usd_to_cad: float = 1.38,
) -> BatchScoreIngestResponse:
    """Validate and persist manual/agent batch scores with hard-rule enforcement."""
    dossier = get_dossier(session, user_id)
    dossier_input, work_auth, guardrails = _dossier_to_scoring_input(dossier)

    now = datetime.now(UTC)
    ingested = 0
    hard_rule_overrides = 0
    not_found_job_ids: list[str] = []
    results: list[ScoredJobResultItem] = []

    for item in payload.scores:
        job = session.get(Job, item.job_id)
        if job is None:
            not_found_job_ids.append(item.job_id)
            continue

        state = session.scalar(
            select(UserJobState).where(
                UserJobState.user_id == user_id,
                UserJobState.job_id == job.id,
            )
        )
        if state is None:
            state = UserJobState(
                user_id=user_id,
                job_id=job.id,
                salary_status="unlisted",
                triage_status="pending_flare",
                updated_at=now,
            )
            session.add(state)
            session.flush()

        territory = (
            session.get(Territory, state.matched_territory_id)
            if state.matched_territory_id
            else None
        )
        raw_output = FlareScoreOutput(
            score=item.score,
            flare=item.flare,
            landing_odds=item.landing_odds,
            best_archetype=item.best_archetype,
            dealbreakers=list(item.dealbreakers),
            why_fit=item.why_fit,
            main_gap=item.main_gap,
            resume_angle=item.resume_angle,
        )
        result_item = _persist_evaluated_state(
            job=job,
            state=state,
            territory=territory,
            raw_output=raw_output,
            work_auth=work_auth,
            guardrails=guardrails,
            provider_name=payload.provider,
            model_name=payload.model,
            usd_to_cad=usd_to_cad,
            now=now,
            effective_yoe=dossier_input.effective_years_of_experience,
            yoe_green_max_overage=dossier_input.yoe_green_max_overage,
            yoe_amber_max_overage=dossier_input.yoe_amber_max_overage,
            education=dossier_input.education,
        )
        results.append(result_item)
        ingested += 1
        if result_item.hard_rule_triggered:
            hard_rule_overrides += 1

    session.commit()
    return BatchScoreIngestResponse(
        ingested=ingested,
        hard_rule_overrides=hard_rule_overrides,
        not_found_job_ids=not_found_job_ids,
        results=results,
    )


def update_job_status(
    session: Session,
    *,
    user_id: str,
    job_id: str,
    payload: JobStatusUpdateRequest,
) -> tuple[Job, UserJobState, Territory | None]:
    """Update a user's triage_status (saved/applied/dismissed) and/or notes."""
    stmt = (
        select(Job, UserJobState, Territory)
        .join(UserJobState, UserJobState.job_id == Job.id)
        .outerjoin(Territory, Territory.id == UserJobState.matched_territory_id)
        .where(Job.id == job_id, UserJobState.user_id == user_id)
    )
    row = session.execute(stmt).first()
    if row is None:
        raise LookupError(f"Job '{job_id}' not found.")

    job, state, territory = row
    now = datetime.now(UTC)
    if "applied_tailor_session_id" in payload.model_fields_set:
        if payload.applied_tailor_session_id is not None:
            tailor_session = session.scalar(
                select(TailorSession).where(
                    TailorSession.id == payload.applied_tailor_session_id,
                    TailorSession.user_id == user_id,
                )
            )
            if tailor_session is None:
                raise LookupError(
                    f"Tailor session '{payload.applied_tailor_session_id}' not found."
                )
            if tailor_session.job_id != job_id:
                raise ValueError(
                    f"Tailor session '{payload.applied_tailor_session_id}' belongs to a "
                    f"different job ('{tailor_session.job_id}')."
                )
        state.applied_tailor_session_id = payload.applied_tailor_session_id
    if "triage_status" in payload.model_fields_set and payload.triage_status is not None:
        state.triage_status = payload.triage_status
    if "notes" in payload.model_fields_set:
        state.notes = payload.notes
    state.status_updated_at = now
    state.updated_at = now

    session.commit()
    session.refresh(state)
    return job, state, territory
