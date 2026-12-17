"""Digest notification orchestration, threshold filtering, and deduplication."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.config import Settings
from outwall.models import Company, Job, Territory, UserJobState, UserSchedule
from outwall.notifications.base import (
    DigestJobEntry,
    NotificationAdapter,
    format_salary_vs_floor,
)
from outwall.notifications.email import EmailSmtpAdapter, SmtpFactory
from outwall.notifications.ntfy import NtfyAdapter
from outwall.notifications.webhook import WebhookAdapter
from outwall.schemas import (
    NotificationChannelResult,
    NotificationChannelsStatus,
    TestNotificationResponse,
)


def _build_adapters(
    settings: Settings,
    *,
    http_client: httpx.Client | None = None,
    smtp_factory: SmtpFactory | None = None,
) -> list[NotificationAdapter]:
    return [
        WebhookAdapter(
            url=settings.notify_webhook_url,
            bearer_token=settings.notify_webhook_bearer_token,
            http_client=http_client,
        ),
        NtfyAdapter(
            url=settings.notify_ntfy_url,
            token=settings.notify_ntfy_token,
            priority=settings.notify_ntfy_priority,
            http_client=http_client,
        ),
        EmailSmtpAdapter(
            host=settings.notify_smtp_host,
            port=settings.notify_smtp_port,
            username=settings.notify_smtp_username,
            password=settings.notify_smtp_password,
            from_addr=settings.notify_smtp_from,
            to_addr=settings.notify_smtp_to,
            use_tls=settings.notify_smtp_use_tls,
            smtp_factory=smtp_factory,
        ),
    ]


def get_notification_channels_status(settings: Settings) -> NotificationChannelsStatus:
    """Return non-secret boolean flags indicating which .env adapters are configured."""
    adapters = _build_adapters(settings)
    status_map = {a.channel_name: a.is_configured() for a in adapters}
    return NotificationChannelsStatus(
        webhook_configured=status_map.get("webhook", False),
        ntfy_configured=status_map.get("ntfy", False),
        email_configured=status_map.get("email", False),
    )


def dispatch_digest_for_user(
    session: Session,
    *,
    user_id: str,
    settings: Settings,
    http_client: httpx.Client | None = None,
    smtp_factory: SmtpFactory | None = None,
    now: datetime | None = None,
) -> list[NotificationChannelResult]:
    """Send deduplicated digest for unnotified qualifying Flares and stamp notified_at."""
    schedule = session.scalar(
        select(UserSchedule).where(UserSchedule.user_id == user_id)
    )
    if schedule is not None and not schedule.notify_enabled:
        return []

    min_flare = schedule.notify_min_flare if schedule is not None else "green"
    allowed_flares = ("green", "amber") if min_flare == "amber" else ("green",)

    configured_adapters = [
        a
        for a in _build_adapters(
            settings, http_client=http_client, smtp_factory=smtp_factory
        )
        if a.is_configured()
    ]
    if not configured_adapters:
        return []

    stmt = (
        select(UserJobState, Job, Company, Territory)
        .join(Job, Job.id == UserJobState.job_id)
        .join(Company, Company.id == Job.company_id)
        .outerjoin(Territory, Territory.id == UserJobState.matched_territory_id)
        .where(
            UserJobState.user_id == user_id,
            UserJobState.triage_status == "scored",
            UserJobState.notified_at.is_(None),
            UserJobState.flare.in_(allowed_flares),
        )
        .order_by(UserJobState.ai_score.desc(), UserJobState.pre_score.desc())
    )
    rows = session.execute(stmt).all()
    if not rows:
        return []

    entries = [
        DigestJobEntry(
            job_id=job.id,
            title=job.title,
            company_id=company.id,
            company_name=company.name,
            flare=state.flare or "green",
            ai_score=state.ai_score,
            landing_odds=state.landing_odds,
            territory_label=territory.label if territory else None,
            salary_status=state.salary_status,
            salary_summary=format_salary_vs_floor(job, state, territory),
            url=job.url,
            why_fit=state.why_fit,
        )
        for state, job, company, territory in rows
    ]

    results = [
        adapter.send(entries, public_url=settings.public_url, is_test=False)
        for adapter in configured_adapters
    ]
    if any(r.ok for r in results):
        stamped_at = now or datetime.now(UTC)
        for state, _job, _company, _territory in rows:
            state.notified_at = stamped_at
            state.updated_at = stamped_at
        session.commit()

    return results


def send_test_notification(
    settings: Settings,
    *,
    http_client: httpx.Client | None = None,
    smtp_factory: SmtpFactory | None = None,
) -> TestNotificationResponse:
    """Exercise all configured notification adapters without mutating DB state."""
    configured_adapters = [
        a
        for a in _build_adapters(
            settings, http_client=http_client, smtp_factory=smtp_factory
        )
        if a.is_configured()
    ]
    if not configured_adapters:
        return TestNotificationResponse(configured_count=0, sent_count=0, results=[])

    synthetic_entry = DigestJobEntry(
        job_id="test-notification",
        title="Principal Systems Engineer (Test Alert)",
        company_id="outwall",
        company_name="Outwall Scout HQ",
        flare="green",
        ai_score=94,
        landing_odds="High",
        territory_label="Toronto, ON",
        salary_status="meets_floor",
        salary_summary="CAD 220,000 - 250,000 vs. floor CAD 190,000 (meets_floor)",
        url=settings.public_url.rstrip("/"),
        why_fit="Synthetic verification alert confirming digest channel connectivity.",
    )
    results = [
        adapter.send([synthetic_entry], public_url=settings.public_url, is_test=True)
        for adapter in configured_adapters
    ]
    return TestNotificationResponse(
        configured_count=len(configured_adapters),
        sent_count=sum(1 for r in results if r.ok),
        results=results,
    )
