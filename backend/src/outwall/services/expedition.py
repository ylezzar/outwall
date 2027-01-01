"""Expedition ingestion and deterministic Stage-2 filtering orchestration."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.connectors import (
    CircuitOpenError,
    NormalizedJob,
    PoliteHttpClient,
    PortalChallengeError,
    RateLimitError,
    get_connector,
)
from outwall.filtering import (
    FilterConfig,
    evaluate_full_job,
    evaluate_pre_detail,
    filter_config_from_defaults,
    is_placeholder_location,
)
from outwall.models import Company, Expedition, Job, Territory, UserJobState

_PRESERVED_TRIAGE_STATUSES = frozenset({"saved", "applied", "dismissed", "scored"})


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _is_within_refresh_cooldown(
    session: Session, company: Company, now: datetime
) -> bool:
    """Return True if company succeeded in a completed expedition within min_refresh_hours."""
    raw_hours = (company.connector_config_json or {}).get("min_refresh_hours")
    if raw_hours is None or raw_hours == "" or isinstance(raw_hours, bool):
        return False
    try:
        hours = float(raw_hours)
    except (TypeError, ValueError):
        return False
    if hours <= 0:
        return False

    cutoff = _ensure_utc(now) - timedelta(hours=hours)
    recent_expeditions = session.scalars(
        select(Expedition)
        .where(
            Expedition.status == "completed",
            Expedition.finished_at.is_not(None),
        )
        .order_by(Expedition.finished_at.desc())
        .limit(100)
    ).all()

    for exp in recent_expeditions:
        if exp.finished_at is None:
            continue
        finished_utc = _ensure_utc(exp.finished_at)
        if finished_utc < cutoff:
            break
        if company.id not in (exp.company_ids_json or []):
            continue
        stats = exp.stats_json or {}
        if company.id in (stats.get("errors") or {}):
            continue
        if company.id in (stats.get("skipped_cooldown") or []):
            continue
        return True
    return False


def _apply_detail_to_job(job: Job, detailed: NormalizedJob) -> None:
    job.locations_json = detailed.locations
    job.location_raw = detailed.location_raw
    job.url = detailed.url
    if detailed.posted_date:
        job.posted_date = detailed.posted_date
    if detailed.posted_at is not None:
        job.posted_at = detailed.posted_at
    if detailed.description_text:
        job.description_text = detailed.description_text
    if detailed.salary_raw:
        job.salary_raw = detailed.salary_raw
    if detailed.workplace_type is not None:
        job.workplace_type = detailed.workplace_type


def run_expedition(
    session: Session,
    http_client: PoliteHttpClient,
    *,
    user_id: str,
    company_ids: list[str] | None = None,
    max_batch: int = 50,
    filter_config: FilterConfig | None = None,
    usd_to_cad: float = 1.38,
    max_workers: int = 4,
    trigger_source: str = "manual",
    out_newly_unseen_ready_ids: list[str] | None = None,
    out_ready_for_flare_ids: list[str] | None = None,
    out_newly_ready_ids: list[str] | None = None,
) -> Expedition:
    """Run ingestion and Stage-2 filtering across target companies and persist results."""
    if company_ids is not None:
        companies = list(
            session.scalars(
                select(Company).where(Company.id.in_(company_ids)).order_by(Company.id)
            ).all()
        )
        found_ids = {c.id for c in companies}
        missing = [cid for cid in company_ids if cid not in found_ids]
        if missing:
            raise LookupError(f"Unknown company_ids: {', '.join(missing)}")
    else:
        companies = list(
            session.scalars(
                select(Company).where(Company.enabled.is_(True)).order_by(Company.id)
            ).all()
        )

    started_at = datetime.now(UTC)
    target_ids = [c.id for c in companies]
    expedition = Expedition(
        triggered_by_user_id=user_id,
        started_at=started_at,
        status="running",
        trigger_source=trigger_source,
        company_ids_json=target_ids,
        stats_json={},
    )
    session.add(expedition)
    session.commit()
    session.refresh(expedition)

    territories = list(
        session.scalars(
            select(Territory)
            .where(Territory.user_id == user_id)
            .order_by(Territory.priority, Territory.slug)
        ).all()
    )
    cfg = filter_config or filter_config_from_defaults()

    stats: dict[str, object] = {
        "raw_fetched": 0,
        "new_unseen": 0,
        "territory_matched": 0,
        "passed_pre_filter": 0,
        "salary_rejected": 0,
        "ready_for_flare": 0,
        "queued_for_scoring": 0,
        "errors": {},
    }
    errors: dict[str, str] = {}
    skipped_cooldown: list[str] = []
    detail_fetches_used = 0
    newly_unseen_job_ids: set[str] = set()

    for company in companies:
        now = datetime.now(UTC)
        if _is_within_refresh_cooldown(session, company, now):
            skipped_cooldown.append(company.id)
            continue
        try:
            connector = get_connector(
                connector_type=company.connector_type,
                company_id=company.id,
                config=company.connector_config_json or {},
                http_client=http_client,
            )
            raw_jobs = connector.list_jobs()
            company.last_checked_at = now
            company.last_error = None
        except Exception as exc:
            err_msg = str(exc)
            errors[company.id] = err_msg
            company.last_checked_at = now
            company.last_error = err_msg
            session.commit()
            continue

        stats["raw_fetched"] = int(stats["raw_fetched"]) + len(raw_jobs)

        existing_jobs = list(
            session.scalars(select(Job).where(Job.company_id == company.id)).all()
        )
        jobs_by_ext = {j.external_id: j for j in existing_jobs}

        candidates_for_full_eval: list[tuple[Job, NormalizedJob]] = []
        need_detail: list[tuple[Job, NormalizedJob]] = []

        for norm_job in raw_jobs:
            job = jobs_by_ext.get(norm_job.external_id)
            if job is None:
                job = Job(
                    company_id=company.id,
                    external_id=norm_job.external_id,
                    title=norm_job.title,
                    location_raw=norm_job.location_raw,
                    locations_json=norm_job.locations,
                    team=norm_job.team,
                    url=norm_job.url,
                    posted_date=norm_job.posted_date,
                    posted_at=norm_job.posted_at,
                    description_text=norm_job.description_text,
                    salary_raw=norm_job.salary_raw,
                    workplace_type=norm_job.workplace_type,
                    first_seen_at=now,
                    last_seen_at=now,
                )
                session.add(job)
                session.flush()
                jobs_by_ext[norm_job.external_id] = job
                newly_unseen_job_ids.add(job.id)
                stats["new_unseen"] = int(stats["new_unseen"]) + 1
            else:
                existing_locs = list(job.locations_json or [])
                existing_loc_raw = job.location_raw or ""
                existing_has_resolved_locs = bool(
                    (existing_locs or existing_loc_raw.strip())
                    and not is_placeholder_location(existing_locs, existing_loc_raw)
                )
                incoming_is_placeholder = is_placeholder_location(
                    norm_job.locations, norm_job.location_raw
                )

                job.title = norm_job.title
                if incoming_is_placeholder and existing_has_resolved_locs:
                    norm_job.locations = existing_locs
                    norm_job.location_raw = existing_loc_raw
                else:
                    job.location_raw = norm_job.location_raw
                    job.locations_json = norm_job.locations
                job.team = norm_job.team
                job.url = norm_job.url
                job.posted_date = norm_job.posted_date
                if norm_job.posted_at is not None:
                    job.posted_at = norm_job.posted_at
                if norm_job.description_text:
                    job.description_text = norm_job.description_text
                elif job.description_text and (
                    existing_has_resolved_locs or not incoming_is_placeholder
                ):
                    norm_job.description_text = job.description_text
                    if job.salary_raw and not norm_job.salary_raw:
                        norm_job.salary_raw = job.salary_raw
                    norm_job.detail_fetched = True
                if norm_job.salary_raw:
                    job.salary_raw = norm_job.salary_raw
                if norm_job.workplace_type is not None:
                    job.workplace_type = norm_job.workplace_type
                elif job.workplace_type:
                    norm_job.workplace_type = job.workplace_type  # type: ignore[assignment]
                job.last_seen_at = now

            user_state = session.scalar(
                select(UserJobState).where(
                    UserJobState.user_id == user_id,
                    UserJobState.job_id == job.id,
                )
            )
            if user_state is not None and user_state.triage_status in _PRESERVED_TRIAGE_STATUSES:
                user_state.updated_at = now
                continue

            pre = evaluate_pre_detail(
                title=norm_job.title,
                team=norm_job.team,
                locations=norm_job.locations,
                location_raw=norm_job.location_raw,
                territories=territories,
                filter_config=cfg,
                workplace_type=norm_job.workplace_type,
            )

            if not pre.passed:
                if user_state is None:
                    user_state = UserJobState(
                        user_id=user_id,
                        job_id=job.id,
                        triage_status=pre.triage_status or "filtered_location",
                        filter_reason=pre.filter_reason,
                        salary_status="unlisted",
                        last_expedition_id=expedition.id,
                        updated_at=now,
                    )
                    session.add(user_state)
                else:
                    user_state.triage_status = pre.triage_status or "filtered_location"
                    user_state.filter_reason = pre.filter_reason
                    user_state.matched_territory_id = None
                    user_state.matched_territories_json = []
                    user_state.pre_score = 0
                    user_state.matched_keywords_json = []
                    user_state.salary_status = "unlisted"
                    user_state.last_expedition_id = expedition.id
                    user_state.updated_at = now
                continue

            requires_detail = (
                pre.deferred_placeholder
                or not norm_job.detail_fetched
                or not norm_job.description_text
            )
            if requires_detail:
                if detail_fetches_used < max_batch:
                    detail_fetches_used += 1
                    need_detail.append((job, norm_job))
                else:
                    candidates_for_full_eval.append((job, norm_job))
            else:
                candidates_for_full_eval.append((job, norm_job))

        # Release any SQLite write lock before slow network detail fetches.
        session.commit()

        if need_detail:
            connector_cap = connector.detail_fetch_max_workers
            effective_workers = (
                min(max_workers, connector_cap)
                if connector_cap is not None
                else max_workers
            )
            worker_count = max(1, min(effective_workers, len(need_detail)))
            if worker_count == 1:
                for job, norm_job in need_detail:
                    try:
                        detailed = connector.fetch_detail(norm_job)
                        _apply_detail_to_job(job, detailed)
                        candidates_for_full_eval.append((job, detailed))
                    except (RateLimitError, PortalChallengeError, CircuitOpenError) as exc:
                        errors[f"{company.id}:{norm_job.external_id}"] = str(exc)
                        break
                    except Exception as exc:
                        errors[f"{company.id}:{norm_job.external_id}"] = str(exc)
            else:
                with ThreadPoolExecutor(max_workers=worker_count) as pool:
                    future_map = {
                        pool.submit(connector.fetch_detail, norm_job): (job, norm_job)
                        for job, norm_job in need_detail
                    }
                    for future in as_completed(future_map):
                        job, norm_job = future_map[future]
                        try:
                            detailed = future.result()
                            _apply_detail_to_job(job, detailed)
                            candidates_for_full_eval.append((job, detailed))
                        except Exception as exc:
                            errors[f"{company.id}:{norm_job.external_id}"] = str(exc)

        for job, norm_job in candidates_for_full_eval:
            result = evaluate_full_job(
                title=job.title,
                team=job.team,
                locations=norm_job.locations,
                location_raw=norm_job.location_raw,
                description_text=job.description_text,
                salary_raw_hint=norm_job.salary_raw,
                broad_portal=company.broad_portal,
                territories=territories,
                filter_config=cfg,
                usd_to_cad=usd_to_cad,
                workplace_type=norm_job.workplace_type or job.workplace_type,
            )

            user_state = session.scalar(
                select(UserJobState).where(
                    UserJobState.user_id == user_id,
                    UserJobState.job_id == job.id,
                )
            )
            prev_triage_status = user_state.triage_status if user_state is not None else None

            if result.matched_territory is not None:
                stats["territory_matched"] = int(stats["territory_matched"]) + 1
            if result.triage_status in {"filtered_salary", "pending_flare"}:
                stats["passed_pre_filter"] = int(stats["passed_pre_filter"]) + 1
            if result.triage_status == "filtered_salary":
                stats["salary_rejected"] = int(stats["salary_rejected"]) + 1
            elif result.triage_status == "pending_flare":
                stats["ready_for_flare"] = int(stats["ready_for_flare"]) + 1
                if prev_triage_status not in _PRESERVED_TRIAGE_STATUSES:
                    if (
                        out_ready_for_flare_ids is not None
                        and job.id not in out_ready_for_flare_ids
                    ):
                        out_ready_for_flare_ids.append(job.id)
                    if (
                        out_newly_ready_ids is not None
                        and prev_triage_status != "pending_flare"
                        and job.id not in out_newly_ready_ids
                    ):
                        out_newly_ready_ids.append(job.id)
                    if (
                        out_newly_unseen_ready_ids is not None
                        and job.id in newly_unseen_job_ids
                        and job.id not in out_newly_unseen_ready_ids
                    ):
                        out_newly_unseen_ready_ids.append(job.id)

            if result.salary.salary_min is not None or result.salary.salary_max is not None:
                job.salary_min = result.salary.salary_min
                job.salary_max = result.salary.salary_max
                job.salary_currency = result.salary.salary_currency
                job.salary_raw = result.salary.salary_raw

            matched_territory_id = (
                result.matched_territory.id if result.matched_territory else None
            )
            if user_state is None:
                session.add(
                    UserJobState(
                        user_id=user_id,
                        job_id=job.id,
                        matched_territory_id=matched_territory_id,
                        matched_territories_json=result.matched_territory_slugs,
                        pre_score=result.pre_score,
                        matched_keywords_json=result.matched_keywords,
                        salary_status=result.salary_status,
                        triage_status=result.triage_status,
                        filter_reason=result.filter_reason,
                        last_expedition_id=expedition.id,
                        updated_at=now,
                    )
                )
            elif user_state.triage_status not in _PRESERVED_TRIAGE_STATUSES:
                user_state.matched_territory_id = matched_territory_id
                user_state.matched_territories_json = result.matched_territory_slugs
                user_state.pre_score = result.pre_score
                user_state.matched_keywords_json = result.matched_keywords
                user_state.salary_status = result.salary_status
                user_state.triage_status = result.triage_status
                user_state.filter_reason = result.filter_reason
                user_state.last_expedition_id = expedition.id
                user_state.updated_at = now

        session.commit()

    stats["errors"] = errors
    if skipped_cooldown:
        stats["skipped_cooldown"] = skipped_cooldown
    expedition.finished_at = datetime.now(UTC)
    expedition.status = "completed"
    expedition.stats_json = stats
    session.commit()
    session.refresh(expedition)
    return expedition
