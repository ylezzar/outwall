"""Recurring schedule validation, DST-aware next-run calculation, and CRUD helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.config import Settings
from outwall.models import Company, UserSchedule
from outwall.notifications.service import get_notification_channels_status
from outwall.schemas import ScheduleResponse, ScheduleUpdateRequest


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone(UTC) if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def validate_cron_expression(expr: str) -> str:
    """Validate a strict 5-field cron expression."""
    cleaned = " ".join(expr.strip().split())
    parts = cleaned.split(" ")
    if len(parts) != 5 or not croniter.is_valid(cleaned):
        raise ValueError(
            f"Invalid 5-field cron expression '{expr}'. Example: '0 8 * * *'."
        )
    return cleaned


def validate_timezone(tz_name: str) -> str:
    """Validate an IANA timezone name."""
    cleaned = tz_name.strip()
    if not cleaned:
        raise ValueError("Timezone must not be empty.")
    try:
        ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown IANA timezone '{tz_name}'.") from exc
    return cleaned


def compute_next_run_at(
    cron_expression: str,
    timezone_name: str,
    *,
    after: datetime | None = None,
) -> datetime:
    """Compute the next UTC trigger timestamp from a local IANA timezone cron schedule."""
    tz = ZoneInfo(timezone_name)
    ref_utc = after or datetime.now(UTC)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=UTC)
    local_ref = ref_utc.astimezone(tz)
    next_local = croniter(cron_expression, local_ref).get_next(datetime)
    if next_local.tzinfo is None:
        next_local = next_local.replace(tzinfo=tz)
    return next_local.astimezone(UTC)


def get_or_create_schedule(session: Session, user_id: str) -> UserSchedule:
    """Return existing user schedule or initialize disabled defaults."""
    schedule = session.scalar(
        select(UserSchedule).where(UserSchedule.user_id == user_id)
    )
    if schedule is None:
        schedule = UserSchedule(
            user_id=user_id,
            enabled=False,
            cron_expression="0 8 * * *",
            timezone="America/Toronto",
            company_ids_json=None,
            max_batch=50,
            auto_score=True,
            notify_enabled=True,
            notify_min_flare="green",
        )
        session.add(schedule)
        session.commit()
        session.refresh(schedule)
    return schedule


def schedule_to_response(
    schedule: UserSchedule,
    settings: Settings,
    *,
    now: datetime | None = None,
    lock_ttl_seconds: int = 1800,
) -> ScheduleResponse:
    """Convert ORM UserSchedule + .env channel status into ScheduleResponse."""
    ref = _ensure_utc(now) or datetime.now(UTC)
    lock_active = False
    if schedule.running_lock_owner and schedule.running_lock_acquired_at:
        acquired = _ensure_utc(schedule.running_lock_acquired_at)
        if acquired is not None:
            lock_active = (ref - acquired).total_seconds() < lock_ttl_seconds

    min_flare = "amber" if schedule.notify_min_flare == "amber" else "green"
    return ScheduleResponse(
        id=schedule.id,
        user_id=schedule.user_id,
        enabled=schedule.enabled,
        cron_expression=schedule.cron_expression,
        timezone=schedule.timezone,
        company_ids=list(schedule.company_ids_json)
        if schedule.company_ids_json is not None
        else None,
        max_batch=schedule.max_batch,
        auto_score=schedule.auto_score,
        notify_enabled=schedule.notify_enabled,
        notify_min_flare=min_flare,
        next_run_at=_ensure_utc(schedule.next_run_at),
        last_run_at=_ensure_utc(schedule.last_run_at),
        last_expedition_id=schedule.last_expedition_id,
        last_status=schedule.last_status,
        last_error=schedule.last_error,
        running_lock_active=lock_active,
        notification_channels=get_notification_channels_status(settings),
        updated_at=_ensure_utc(schedule.updated_at) or ref,
    )


def update_user_schedule(
    session: Session,
    *,
    user_id: str,
    payload: ScheduleUpdateRequest,
    settings: Settings,
    now: datetime | None = None,
) -> ScheduleResponse:
    """Validate and persist recurring expedition schedule settings."""
    cron_expr = validate_cron_expression(payload.cron_expression)
    tz_name = validate_timezone(payload.timezone)

    cleaned_company_ids: list[str] | None = None
    if payload.company_ids is not None:
        cleaned_company_ids = [cid.strip() for cid in payload.company_ids if cid.strip()]
        if cleaned_company_ids:
            found = set(
                session.scalars(
                    select(Company.id).where(Company.id.in_(cleaned_company_ids))
                ).all()
            )
            missing = [cid for cid in cleaned_company_ids if cid not in found]
            if missing:
                raise LookupError(f"Unknown company_ids: {', '.join(missing)}")
        else:
            cleaned_company_ids = None

    schedule = get_or_create_schedule(session, user_id)
    ref = now or datetime.now(UTC)

    schedule.enabled = payload.enabled
    schedule.cron_expression = cron_expr
    schedule.timezone = tz_name
    schedule.company_ids_json = cleaned_company_ids
    schedule.max_batch = payload.max_batch
    schedule.auto_score = payload.auto_score
    schedule.notify_enabled = payload.notify_enabled
    schedule.notify_min_flare = payload.notify_min_flare
    schedule.next_run_at = (
        compute_next_run_at(cron_expr, tz_name, after=ref) if payload.enabled else None
    )
    schedule.updated_at = ref
    session.commit()
    session.refresh(schedule)
    return schedule_to_response(
        schedule,
        settings,
        now=ref,
        lock_ttl_seconds=settings.schedule_lock_ttl_seconds,
    )
