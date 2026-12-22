"""Greenhouse public Job Board API connector."""

from __future__ import annotations

from typing import Any

from outwall.connectors.base import (
    BaseConnector,
    ConnectorError,
    HealthCheckResult,
    NormalizedJob,
    dedupe_preserve_order,
    html_to_text,
)
from outwall.connectors.dates import parse_posted_at

_GREENHOUSE_BOARD_URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
_GREENHOUSE_DETAIL_URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{job_id}"


def _collect_greenhouse_locations(row: dict[str, Any]) -> list[str]:
    locs: list[str] = []
    loc_obj = row.get("location")
    if isinstance(loc_obj, dict) and loc_obj.get("name"):
        for part in str(loc_obj["name"]).split(";"):
            if part.strip():
                locs.append(part.strip())

    for office in row.get("offices") or []:
        if isinstance(office, dict):
            name = str(office.get("name") or "").strip()
            location = str(office.get("location") or "").strip()
            for candidate in (location, name):
                for part in candidate.split(";"):
                    if part.strip():
                        locs.append(part.strip())
    return dedupe_preserve_order(locs)


class GreenhouseConnector(BaseConnector):
    """Connector for Greenhouse public boards (`boards-api.greenhouse.io`)."""

    connector_type = "greenhouse"

    def _board_token(self) -> str:
        token = str(self.config.get("board_token", "")).strip()
        if not token:
            raise ConnectorError(f"Greenhouse board_token missing for {self.company_id}")
        return token

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            url = _GREENHOUSE_BOARD_URL.format(token=self._board_token())
            data = self.http_client.get_json(
                url, params={"content": "false"}, bypass_circuit=bypass_circuit
            )
            jobs = data.get("jobs") if isinstance(data, dict) else []
            jobs_list = jobs or []
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(jobs_list),
                note=f"Greenhouse board returned {len(jobs_list)} postings",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        url = _GREENHOUSE_BOARD_URL.format(token=self._board_token())
        data = self.http_client.get_json(url, params={"content": "true"})
        if not isinstance(data, dict):
            raise ConnectorError("Unexpected Greenhouse payload type")

        results: list[NormalizedJob] = []
        for row in data.get("jobs") or []:
            ext_id = str(row.get("id") or "").strip()
            if not ext_id:
                continue
            locs = _collect_greenhouse_locations(row)
            depts = row.get("departments") or []
            team: str | None = None
            if isinstance(depts, list) and depts and isinstance(depts[0], dict):
                team = str(depts[0].get("name") or "").strip() or None

            content = html_to_text(row.get("content"))
            posted_raw = str(row["updated_at"]) if row.get("updated_at") else None
            results.append(
                NormalizedJob(
                    external_id=ext_id,
                    title=str(row.get("title") or "").strip(),
                    location_raw=" | ".join(locs),
                    locations=locs,
                    team=team,
                    url=str(row.get("absolute_url") or "").strip(),
                    posted_date=posted_raw,
                    posted_at=parse_posted_at(posted_raw),
                    description_text=content or None,
                    detail_fetched=bool(content),
                )
            )
        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        if job.detail_fetched and job.description_text:
            return job
        url = _GREENHOUSE_DETAIL_URL.format(
            token=self._board_token(), job_id=job.external_id
        )
        data = self.http_client.get_json(url)
        if not isinstance(data, dict):
            raise ConnectorError(f"Unexpected Greenhouse detail payload for {job.external_id}")
        content = html_to_text(data.get("content"))
        if content:
            job.description_text = content
        detail_locs = _collect_greenhouse_locations(data)
        if detail_locs:
            job.locations = dedupe_preserve_order(job.locations + detail_locs)
            job.location_raw = " | ".join(job.locations)
        job.detail_fetched = True
        return job
