"""Lever Postings public API connector."""

from __future__ import annotations

from typing import Any

from outwall.connectors.base import (
    BaseConnector,
    ConnectorError,
    HealthCheckResult,
    NormalizedJob,
    dedupe_preserve_order,
    html_to_text,
    normalize_workplace_type,
)
from outwall.connectors.dates import parse_posted_at

_LEVER_POSTINGS_URL = "https://api.lever.co/v0/postings/{site}"


def _format_lever_salary_range(salary_range: Any) -> str | None:
    if not isinstance(salary_range, dict):
        return None
    low = salary_range.get("min")
    high = salary_range.get("max")
    interval = str(salary_range.get("interval") or "per-year-salary").lower()
    if low is None and high is None:
        return None
    if "hour" in interval or "month" in interval or "week" in interval:
        return None
    currency = str(salary_range.get("currency") or "USD").upper()
    prefix = "CA$" if currency == "CAD" else "$"
    if low is not None and high is not None:
        return f"{prefix}{int(low):,} - {prefix}{int(high):,} {currency}"
    bound = int(high if high is not None else low)
    return f"{prefix}{bound:,} {currency} annual"


class LeverConnector(BaseConnector):
    """Connector for Lever public postings (`api.lever.co/v0/postings`)."""

    connector_type = "lever"

    def _site(self) -> str:
        site = str(self.config.get("site", "")).strip()
        if not site:
            raise ConnectorError(f"Lever site missing for {self.company_id}")
        return site

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            url = _LEVER_POSTINGS_URL.format(site=self._site())
            data = self.http_client.get_json(
                url, params={"mode": "json", "limit": 10}, bypass_circuit=bypass_circuit
            )
            rows = data if isinstance(data, list) else []
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(rows),
                note=f"Lever returned {len(rows)} sample postings",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        url = _LEVER_POSTINGS_URL.format(site=self._site())
        data = self.http_client.get_json(url, params={"mode": "json"})
        if not isinstance(data, list):
            raise ConnectorError("Unexpected Lever payload type")

        results: list[NormalizedJob] = []
        for row in data:
            ext_id = str(row.get("id") or "").strip()
            if not ext_id:
                continue

            cats = row.get("categories") or {}
            locs: list[str] = []
            if isinstance(cats, dict):
                for loc in cats.get("allLocations") or []:
                    if isinstance(loc, str) and loc.strip():
                        locs.append(loc.strip())
                primary = cats.get("location")
                if isinstance(primary, str) and primary.strip():
                    locs.append(primary.strip())
            locs = dedupe_preserve_order(locs)

            team = None
            if isinstance(cats, dict):
                team = str(cats.get("team") or cats.get("department") or "").strip() or None

            sections: list[str] = []
            main_desc = (
                str(row.get("descriptionPlain") or "").strip()
                or html_to_text(row.get("description"))
            )
            if main_desc:
                sections.append(main_desc)

            for lst in row.get("lists") or []:
                if isinstance(lst, dict):
                    heading = str(lst.get("text") or "").strip()
                    content = html_to_text(lst.get("content"))
                    if heading and content:
                        sections.append(f"{heading}\n{content}")
                    elif content:
                        sections.append(content)

            additional = (
                str(row.get("additionalPlain") or "").strip()
                or html_to_text(row.get("additional"))
            )
            if additional:
                sections.append(additional)

            salary_raw = _format_lever_salary_range(row.get("salaryRange"))
            if salary_raw:
                sections.append(f"Compensation: {salary_raw}")

            desc = "\n\n".join(sections).strip()
            created_at = row.get("createdAt")
            posted_raw = str(created_at) if created_at is not None else None
            results.append(
                NormalizedJob(
                    external_id=ext_id,
                    title=str(row.get("text") or "").strip(),
                    location_raw=" | ".join(locs),
                    locations=locs,
                    team=team,
                    url=str(row.get("hostedUrl") or row.get("applyUrl") or "").strip(),
                    posted_date=posted_raw,
                    posted_at=parse_posted_at(posted_raw),
                    description_text=desc or None,
                    salary_raw=salary_raw,
                    workplace_type=normalize_workplace_type(row.get("workplaceType")),
                    detail_fetched=bool(desc),
                )
            )
        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        if job.detail_fetched and job.description_text:
            return job
        url = f"{_LEVER_POSTINGS_URL.format(site=self._site())}/{job.external_id}"
        row = self.http_client.get_json(url)
        if not isinstance(row, dict):
            raise ConnectorError(f"Unexpected Lever detail payload for {job.external_id}")
        desc = str(row.get("descriptionPlain") or "").strip() or html_to_text(
            row.get("description")
        )
        if desc:
            job.description_text = desc
        job.detail_fetched = True
        return job
