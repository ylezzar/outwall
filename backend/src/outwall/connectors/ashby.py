"""Ashby public Job Board API connector."""

from __future__ import annotations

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

_ASHBY_BOARD_URL = "https://api.ashbyhq.com/posting-api/job-board/{board_name}"


class AshbyConnector(BaseConnector):
    """Connector for Ashby public posting API (`api.ashbyhq.com`)."""

    connector_type = "ashby"

    def _board_name(self) -> str:
        name = str(self.config.get("job_board_name", "")).strip()
        if not name:
            raise ConnectorError(f"Ashby job_board_name missing for {self.company_id}")
        return name

    def _fetch_board(self, *, bypass_circuit: bool = False) -> dict:
        url = _ASHBY_BOARD_URL.format(board_name=self._board_name())
        data = self.http_client.get_json(
            url, params={"includeCompensation": "true"}, bypass_circuit=bypass_circuit
        )
        if not isinstance(data, dict):
            raise ConnectorError("Unexpected Ashby payload type")
        return data

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            data = self._fetch_board(bypass_circuit=bypass_circuit)
            jobs = data.get("jobs") or []
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(jobs),
                note=f"Ashby board returned {len(jobs)} postings",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        data = self._fetch_board()
        results: list[NormalizedJob] = []

        for row in data.get("jobs") or []:
            ext_id = str(row.get("id") or "").strip()
            if not ext_id:
                continue

            locs: list[str] = []
            primary = row.get("location")
            if isinstance(primary, str) and primary.strip():
                locs.append(primary.strip())
            for sec in row.get("secondaryLocations") or []:
                if isinstance(sec, dict) and sec.get("location"):
                    locs.append(str(sec["location"]).strip())
                elif isinstance(sec, str) and sec.strip():
                    locs.append(sec.strip())
            locs = dedupe_preserve_order(locs)

            desc = str(row.get("descriptionPlain") or "").strip() or html_to_text(
                row.get("descriptionHtml")
            )

            comp_obj = row.get("compensation") or {}
            comp_summary = ""
            if isinstance(comp_obj, dict):
                comp_summary = str(
                    comp_obj.get("compensationTierSummary")
                    or comp_obj.get("scrapeableCompensationSalarySummary")
                    or ""
                ).strip()

            if comp_summary and comp_summary not in desc:
                desc = f"{desc}\n\nCompensation: {comp_summary}".strip()

            team = (
                str(row.get("department") or row.get("team") or "").strip() or None
            )
            workplace_type = normalize_workplace_type(row.get("workplaceType"))
            if workplace_type is None and row.get("isRemote") is True:
                workplace_type = "remote"
            posted_raw = str(row["publishedAt"]) if row.get("publishedAt") else None
            results.append(
                NormalizedJob(
                    external_id=ext_id,
                    title=str(row.get("title") or "").strip(),
                    location_raw=" | ".join(locs),
                    locations=locs,
                    team=team,
                    url=str(row.get("jobUrl") or row.get("applyUrl") or "").strip(),
                    posted_date=posted_raw,
                    posted_at=parse_posted_at(posted_raw),
                    description_text=desc or None,
                    salary_raw=comp_summary or None,
                    workplace_type=workplace_type,
                    detail_fetched=bool(desc),
                )
            )

        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        job.detail_fetched = True
        return job
