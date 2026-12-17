"""Base notification contract and digest formatting helpers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from outwall.models import Job, Territory, UserJobState
from outwall.schemas import NotificationChannelResult


@dataclass(frozen=True, slots=True)
class DigestJobEntry:
    """Formatted scored role entry included in a digest notification."""

    job_id: str
    title: str
    company_id: str
    company_name: str
    flare: str
    ai_score: int | None
    landing_odds: str | None
    territory_label: str | None
    salary_status: str
    salary_summary: str
    url: str
    why_fit: str | None


def _fmt_money(amount: int, currency: str | None) -> str:
    curr = (currency or "USD").upper()
    return f"{curr} {amount:,}"


def format_salary_vs_floor(
    job: Job, state: UserJobState, territory: Territory | None
) -> str:
    """Format salary range vs. regional floor summary, preserving unlisted salaries."""
    floor_str = (
        f"{territory.currency} {territory.min_base_salary:,}"
        if territory is not None
        else None
    )
    if job.salary_min is not None and job.salary_max is not None:
        if job.salary_min == job.salary_max:
            sal_str = _fmt_money(job.salary_min, job.salary_currency)
        else:
            curr = (job.salary_currency or "USD").upper()
            sal_str = f"{curr} {job.salary_min:,} - {job.salary_max:,}"
    elif job.salary_max is not None:
        sal_str = f"Up to {_fmt_money(job.salary_max, job.salary_currency)}"
    elif job.salary_min is not None:
        sal_str = f"From {_fmt_money(job.salary_min, job.salary_currency)}"
    elif job.salary_raw:
        sal_str = job.salary_raw
    else:
        sal_str = "Salary unlisted"

    if state.salary_status == "unlisted" and not (
        job.salary_min is not None or job.salary_max is not None
    ):
        sal_str = "Salary unlisted"

    if floor_str:
        return f"{sal_str} vs. floor {floor_str} ({state.salary_status})"
    return f"{sal_str} ({state.salary_status})"


def build_digest_text(
    entries: list[DigestJobEntry],
    *,
    public_url: str,
    is_test: bool = False,
) -> tuple[str, str]:
    """Return (subject, markdown_body) for a list of qualifying digest entries."""
    prefix = "[Outwall Test] " if is_test else ""
    count = len(entries)
    noun = "role" if count == 1 else "roles"
    subject = f"{prefix}Outwall Flare Digest: {count} new high-signal {noun}"

    lines = [
        f"{subject}",
        f"Scout HQ: {public_url.rstrip('/')}",
        "",
    ]
    for idx, entry in enumerate(entries, start=1):
        score_part = f"{entry.ai_score}/100" if entry.ai_score is not None else "n/a"
        flare_label = f"{entry.flare.upper()} FLARE"
        territory_part = f" — {entry.territory_label}" if entry.territory_label else ""
        lines.append(
            f"{idx}. [{flare_label} · {score_part}] {entry.title} @ {entry.company_name}"
            f"{territory_part}"
        )
        lines.append(f"   Salary: {entry.salary_summary}")
        if entry.why_fit:
            lines.append(f"   Fit: {entry.why_fit}")
        lines.append(f"   Apply: {entry.url}")
        lines.append("")
    return subject, "\n".join(lines).strip()


def build_digest_payload(
    entries: list[DigestJobEntry],
    *,
    public_url: str,
    is_test: bool = False,
) -> dict[str, Any]:
    """Build structured JSON payload for webhook notification adapters."""
    subject, text = build_digest_text(entries, public_url=public_url, is_test=is_test)
    return {
        "event": "outwall.test_notification" if is_test else "outwall.flare_digest",
        "is_test": is_test,
        "title": subject,
        "summary": text,
        "public_url": public_url.rstrip("/"),
        "count": len(entries),
        "jobs": [
            {
                "job_id": e.job_id,
                "title": e.title,
                "company_id": e.company_id,
                "company_name": e.company_name,
                "flare": e.flare,
                "ai_score": e.ai_score,
                "landing_odds": e.landing_odds,
                "territory": e.territory_label,
                "salary_status": e.salary_status,
                "salary_summary": e.salary_summary,
                "url": e.url,
                "why_fit": e.why_fit,
            }
            for e in entries
        ],
    }


class NotificationAdapter(ABC):
    """Abstract base class for environment-configured digest notification channels."""

    channel_name: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when required .env configuration is present."""

    @abstractmethod
    def send(
        self,
        entries: list[DigestJobEntry],
        *,
        public_url: str,
        is_test: bool = False,
    ) -> NotificationChannelResult:
        """Send digest notification and return structured delivery status."""
