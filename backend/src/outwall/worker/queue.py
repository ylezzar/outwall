"""DB-backed scoring queue operations: enqueue, claim, recover, pause/resume, status."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from outwall.config import Settings
from outwall.models import (
    Job,
    ScoringQueueItem,
    ScoringWorkerState,
    Territory,
    UserJobState,
)
from outwall.schemas import FallbackTargetStatus, ScoringQueueStatusResponse
from outwall.scoring.providers import resolve_fallback_chain


def _ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def get_or_create_worker_state(session: Session, user_id: str) -> ScoringWorkerState:
    """Fetch or initialize per-user scoring worker state."""
    state = session.get(ScoringWorkerState, user_id)
    if state is None:
        state = ScoringWorkerState(user_id=user_id)
        session.add(state)
        session.commit()
        session.refresh(state)
    return state


def recover_stale_queue_items(
    session: Session,
    *,
    stale_ttl_seconds: int,
    now: datetime | None = None,
) -> int:
    """Reset in_flight items whose lock exceeded stale_ttl_seconds back to queued."""
    ref = now or datetime.now(UTC)
    cutoff = ref - timedelta(seconds=max(1, stale_ttl_seconds))
    stmt = (
        update(ScoringQueueItem)
        .where(
            ScoringQueueItem.status == "in_flight",
            or_(
                ScoringQueueItem.locked_at.is_(None),
                ScoringQueueItem.locked_at < cutoff,
            ),
        )
        .values(
            status="queued",
            locked_by=None,
            locked_at=None,
            updated_at=ref,
        )
        .execution_options(synchronize_session=False)
    )
    res = session.execute(stmt)
    session.commit()
    session.expire_all()
    return int(res.rowcount or 0)


def enqueue_jobs(
    session: Session,
    *,
    user_id: str,
    job_ids: list[str],
    expedition_id: str | None = None,
    now: datetime | None = None,
    include_failed: bool = True,
) -> int:
    """Idempotently enqueue pending_flare jobs for background scoring."""
    if not job_ids:
        return 0
    ref = now or datetime.now(UTC)
    unique_ids = list(dict.fromkeys(job_ids))

    pending_states = list(
        session.scalars(
            select(UserJobState).where(
                UserJobState.user_id == user_id,
                UserJobState.job_id.in_(unique_ids),
                UserJobState.triage_status == "pending_flare",
            )
        ).all()
    )
    if not pending_states:
        return 0

    pending_by_job = {s.job_id: s for s in pending_states}
    existing_items = list(
        session.scalars(
            select(ScoringQueueItem).where(
                ScoringQueueItem.user_id == user_id,
                ScoringQueueItem.job_id.in_(list(pending_by_job.keys())),
            )
        ).all()
    )
    existing_by_job = {item.job_id: item for item in existing_items}

    enqueued = 0
    for job_id, job_state in pending_by_job.items():
        existing = existing_by_job.get(job_id)
        if existing is None:
            session.add(
                ScoringQueueItem(
                    user_id=user_id,
                    job_id=job_id,
                    expedition_id=expedition_id,
                    status="queued",
                    priority_score=job_state.pre_score,
                    attempts=0,
                    next_attempt_at=None,
                    created_at=ref,
                    updated_at=ref,
                )
            )
            enqueued += 1
        elif existing.status == "completed" or (
            include_failed and existing.status == "failed"
        ):
            existing.status = "queued"
            existing.attempts = 0
            existing.priority_score = job_state.pre_score
            existing.expedition_id = expedition_id or existing.expedition_id
            existing.next_attempt_at = None
            existing.locked_by = None
            existing.locked_at = None
            existing.last_error = None
            existing.updated_at = ref
            enqueued += 1

    if enqueued > 0:
        session.commit()
    return enqueued


def enqueue_all_pending(
    session: Session,
    *,
    user_id: str,
    now: datetime | None = None,
) -> int:
    """Enqueue every pending_flare job for the user ordered by pre_score DESC."""
    pending_job_ids = list(
        session.scalars(
            select(UserJobState.job_id)
            .where(
                UserJobState.user_id == user_id,
                UserJobState.triage_status == "pending_flare",
            )
            .order_by(UserJobState.pre_score.desc())
        ).all()
    )
    return enqueue_jobs(session, user_id=user_id, job_ids=pending_job_ids, now=now)


def claim_next_chunk(
    session: Session,
    *,
    user_id: str,
    owner_id: str,
    chunk_size: int,
    now: datetime | None = None,
) -> list[tuple[ScoringQueueItem, Job, UserJobState, Territory | None]]:
    """Claim up to chunk_size eligible queued items ordered by pre_score DESC."""
    ref = now or datetime.now(UTC)

    # First discard stale queue items whose job is no longer pending_flare
    non_pending_ids = list(
        session.scalars(
            select(ScoringQueueItem.id)
            .join(
                UserJobState,
                (UserJobState.user_id == ScoringQueueItem.user_id)
                & (UserJobState.job_id == ScoringQueueItem.job_id),
            )
            .where(
                ScoringQueueItem.user_id == user_id,
                ScoringQueueItem.status == "queued",
                UserJobState.triage_status != "pending_flare",
            )
        ).all()
    )
    if non_pending_ids:
        session.execute(
            update(ScoringQueueItem)
            .where(ScoringQueueItem.id.in_(non_pending_ids))
            .values(status="completed", updated_at=ref)
            .execution_options(synchronize_session=False)
        )
        session.commit()

    stmt = (
        select(ScoringQueueItem, Job, UserJobState, Territory)
        .join(Job, Job.id == ScoringQueueItem.job_id)
        .join(
            UserJobState,
            (UserJobState.user_id == ScoringQueueItem.user_id)
            & (UserJobState.job_id == ScoringQueueItem.job_id),
        )
        .outerjoin(Territory, Territory.id == UserJobState.matched_territory_id)
        .where(
            ScoringQueueItem.user_id == user_id,
            ScoringQueueItem.status == "queued",
            UserJobState.triage_status == "pending_flare",
            or_(
                ScoringQueueItem.next_attempt_at.is_(None),
                ScoringQueueItem.next_attempt_at <= ref,
            ),
        )
        .order_by(
            ScoringQueueItem.priority_score.desc(),
            ScoringQueueItem.created_at.asc(),
        )
        .limit(max(1, chunk_size))
    )
    rows = list(session.execute(stmt).all())
    if not rows:
        return []

    claimed_ids = [item.id for item, _j, _s, _t in rows]
    session.execute(
        update(ScoringQueueItem)
        .where(
            ScoringQueueItem.id.in_(claimed_ids),
            ScoringQueueItem.status == "queued",
        )
        .values(
            status="in_flight",
            locked_by=owner_id,
            locked_at=ref,
            updated_at=ref,
        )
        .execution_options(synchronize_session=False)
    )
    session.commit()
    for item, _j, _s, _t in rows:
        session.refresh(item)
    return [(item, job, state, territory) for item, job, state, territory in rows]


def pause_worker(session: Session, *, user_id: str, now: datetime | None = None) -> None:
    """Persist paused=True for the user's background scoring worker."""
    ref = now or datetime.now(UTC)
    ws = get_or_create_worker_state(session, user_id)
    ws.paused = True
    if ws.status != "running":
        ws.status = "paused"
    ws.updated_at = ref
    session.commit()


def resume_worker(
    session: Session,
    *,
    user_id: str,
    reset_cooldown: bool = False,
    now: datetime | None = None,
) -> None:
    """Persist paused=False and optionally clear cooldown timestamps."""
    ref = now or datetime.now(UTC)
    ws = get_or_create_worker_state(session, user_id)
    ws.paused = False
    if reset_cooldown:
        ws.cooldown_until = None
        ws.consecutive_failures = 0
        session.execute(
            update(ScoringQueueItem)
            .where(
                ScoringQueueItem.user_id == user_id,
                ScoringQueueItem.status == "queued",
            )
            .values(next_attempt_at=None, updated_at=ref)
            .execution_options(synchronize_session=False)
        )
    if ws.status == "paused":
        ws.status = "idle"
    ws.updated_at = ref
    session.commit()


def retry_failed_items(
    session: Session, *, user_id: str, now: datetime | None = None
) -> int:
    """Re-queue failed items whose jobs remain pending_flare."""
    ref = now or datetime.now(UTC)
    failed_items = list(
        session.scalars(
            select(ScoringQueueItem)
            .join(
                UserJobState,
                (UserJobState.user_id == ScoringQueueItem.user_id)
                & (UserJobState.job_id == ScoringQueueItem.job_id),
            )
            .where(
                ScoringQueueItem.user_id == user_id,
                ScoringQueueItem.status == "failed",
                UserJobState.triage_status == "pending_flare",
            )
        ).all()
    )
    for item in failed_items:
        item.status = "queued"
        item.attempts = 0
        item.next_attempt_at = None
        item.locked_by = None
        item.locked_at = None
        item.last_error = None
        item.updated_at = ref
    if failed_items:
        ws = get_or_create_worker_state(session, user_id)
        ws.last_error = None
        ws.updated_at = ref
        session.commit()
    return len(failed_items)


def get_queue_status(
    session: Session,
    *,
    user_id: str,
    settings: Settings,
) -> ScoringQueueStatusResponse:
    """Aggregate live queue counts, worker state, and non-secret fallback chain."""
    ws = get_or_create_worker_state(session, user_id)
    counts_rows = session.execute(
        select(ScoringQueueItem.status, func.count(ScoringQueueItem.id))
        .where(ScoringQueueItem.user_id == user_id)
        .group_by(ScoringQueueItem.status)
    ).all()
    counts = {str(status): int(cnt) for status, cnt in counts_rows}

    pending_backlog = int(
        session.scalar(
            select(func.count(UserJobState.id)).where(
                UserJobState.user_id == user_id,
                UserJobState.triage_status == "pending_flare",
            )
        )
        or 0
    )

    chain = [
        FallbackTargetStatus(
            provider=t.provider,
            model=t.model,
            configured=t.configured,
            reason=t.reason,
        )
        for t in resolve_fallback_chain(settings)
    ]

    effective_status = ws.status
    if ws.paused and effective_status not in {"running"}:
        effective_status = "paused"

    return ScoringQueueStatusResponse(
        user_id=user_id,
        status=effective_status,
        paused=ws.paused,
        queued_count=counts.get("queued", 0),
        in_flight_count=counts.get("in_flight", 0),
        completed_count=counts.get("completed", 0),
        failed_count=counts.get("failed", 0),
        pending_flare_backlog=pending_backlog,
        completed_in_run=ws.completed_in_run,
        failed_in_run=ws.failed_in_run,
        active_provider=ws.active_provider,
        active_model=ws.active_model,
        fallback_index=ws.fallback_index,
        fallback_chain=chain,
        scoring_rpm=settings.scoring_rpm,
        cooldown_until=_ensure_aware(ws.cooldown_until),
        consecutive_failures=ws.consecutive_failures,
        last_error=ws.last_error,
        last_activity_at=_ensure_aware(ws.last_activity_at),
        updated_at=_ensure_aware(ws.updated_at),
    )
