"""SmartRecruiters public Postings API connector."""

from __future__ import annotations

from typing import Any

from outwall.connectors.base import (
    BaseConnector,
    ConnectorError,
    HealthCheckResult,
    NormalizedJob,
    WorkplaceType,
    dedupe_preserve_order,
    html_to_text,
)
from outwall.connectors.dates import parse_posted_at

_SR_LIST_URL = "https://api.smartrecruiters.com/v1/companies/{company}/postings"
_SR_DETAIL_URL = "https://api.smartrecruiters.com/v1/companies/{company}/postings/{posting_id}"


def _format_sr_location(loc_obj: Any) -> str:
    if not isinstance(loc_obj, dict):
        return ""
    full = str(loc_obj.get("fullLocation") or "").strip()
    if full:
        return full
    parts = [
        str(loc_obj.get("city") or "").strip(),
        str(loc_obj.get("region") or "").strip(),
        str(loc_obj.get("country") or "").strip(),
    ]
    return ", ".join([p for p in parts if p])


def _sr_workplace_type(loc_obj: Any) -> WorkplaceType | None:
    if not isinstance(loc_obj, dict):
        return None
    if loc_obj.get("hybrid") is True:
        return "hybrid"
    if loc_obj.get("remote") is True:
        return "remote"
    return None


class SmartRecruitersConnector(BaseConnector):
    """Connector for SmartRecruiters public postings API."""

    connector_type = "smartrecruiters"

    def _company_identifier(self) -> str:
        ident = str(self.config.get("company_identifier", "")).strip()
        if not ident:
            raise ConnectorError(
                f"SmartRecruiters company_identifier missing for {self.company_id}"
            )
        return ident

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            url = _SR_LIST_URL.format(company=self._company_identifier())
            data = self.http_client.get_json(
                url, params={"limit": 10, "offset": 0}, bypass_circuit=bypass_circuit
            )
            rows = data.get("content") if isinstance(data, dict) else []
            rows_list = rows or []
            total = data.get("totalFound", len(rows_list)) if isinstance(data, dict) else 0
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(rows_list),
                note=f"SmartRecruiters returned {len(rows_list)} sample rows (total {total})",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        company_ident = self._company_identifier()
        url = _SR_LIST_URL.format(company=company_ident)
        limit = int(self.config.get("limit", 100))
        max_pages = int(self.config.get("max_pages", 3))
        results: list[NormalizedJob] = []
        seen_ids: set[str] = set()

        for page_idx in range(max_pages):
            offset = page_idx * limit
            data = self.http_client.get_json(url, params={"limit": limit, "offset": offset})
            if not isinstance(data, dict):
                raise ConnectorError("Unexpected SmartRecruiters list payload type")
            rows = data.get("content") or []
            if not rows:
                break

            for row in rows:
                ext_id = str(row.get("id") or "").strip()
                if not ext_id or ext_id in seen_ids:
                    continue
                seen_ids.add(ext_id)

                loc_str = _format_sr_location(row.get("location"))
                locs = dedupe_preserve_order([loc_str]) if loc_str else []
                dept = row.get("department")
                team = (
                    str(dept.get("label") or "").strip()
                    if isinstance(dept, dict)
                    else None
                ) or None

                ref_url = str(row.get("ref") or "").strip()
                posting_url = str(row.get("postingUrl") or "").strip()
                if not posting_url:
                    posting_url = (
                        f"https://jobs.smartrecruiters.com/{company_ident}/{ext_id}"
                        if not ref_url.startswith("https://jobs.")
                        else ref_url
                    )

                posted_raw = (
                    str(row["releasedDate"]) if row.get("releasedDate") else None
                )
                results.append(
                    NormalizedJob(
                        external_id=ext_id,
                        title=str(row.get("name") or "").strip(),
                        location_raw=" | ".join(locs),
                        locations=locs,
                        team=team,
                        url=posting_url,
                        posted_date=posted_raw,
                        posted_at=parse_posted_at(posted_raw),
                        workplace_type=_sr_workplace_type(row.get("location")),
                    )
                )

            if len(rows) < limit:
                break

        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        url = _SR_DETAIL_URL.format(
            company=self._company_identifier(), posting_id=job.external_id
        )
        data = self.http_client.get_json(url)
        if not isinstance(data, dict):
            raise ConnectorError(
                f"Unexpected SmartRecruiters detail payload for {job.external_id}"
            )

        if data.get("postingUrl"):
            job.url = str(data["postingUrl"]).strip()

        loc_str = _format_sr_location(data.get("location"))
        if loc_str:
            job.locations = dedupe_preserve_order(job.locations + [loc_str])
            job.location_raw = " | ".join(job.locations)

        detail_wt = _sr_workplace_type(data.get("location"))
        if detail_wt is not None:
            job.workplace_type = detail_wt

        job_ad = data.get("jobAd") or {}
        sections_obj = job_ad.get("sections") if isinstance(job_ad, dict) else {}
        sections: list[str] = []
        if isinstance(sections_obj, dict):
            for key in (
                "companyDescription",
                "jobDescription",
                "qualifications",
                "additionalInformation",
            ):
                sec = sections_obj.get(key)
                if isinstance(sec, dict):
                    title = str(sec.get("title") or "").strip()
                    text = html_to_text(sec.get("text"))
                    if text:
                        sections.append(f"{title}\n{text}" if title else text)

        if sections:
            job.description_text = "\n\n".join(sections)

        job.detail_fetched = True
        return job
