"""Amazon Jobs public JSON connector."""

from __future__ import annotations

import json
import re
from typing import Any

from outwall.connectors.base import (
    BaseConnector,
    ConnectorError,
    HealthCheckResult,
    NormalizedJob,
    WorkplaceType,
    dedupe_preserve_order,
    html_to_text,
    normalize_workplace_type,
)
from outwall.connectors.dates import parse_posted_at

_AMAZON_SEARCH_URL = "https://www.amazon.jobs/en/search.json"
_AMAZON_DETAIL_URL = "https://www.amazon.jobs/en/jobs/{job_id}.json"
_VIRTUAL_LOC_RE = re.compile(r"(?<![A-Za-z0-9])(?:virtual|remote)(?![A-Za-z0-9])", re.I)


def _amazon_workplace_type(row: dict[str, Any], locs: list[str]) -> WorkplaceType | None:
    """Return remote only for virtual postings; never promote mixed locations."""
    structured = normalize_workplace_type(row.get("location_type"))
    if structured is not None:
        return structured
    if locs and all(_VIRTUAL_LOC_RE.search(loc) for loc in locs):
        return "remote"
    return None


def _parse_amazon_location(entry: Any) -> str:
    if isinstance(entry, dict):
        parts = [
            str(entry.get("city") or "").strip(),
            str(entry.get("region") or entry.get("state") or "").strip(),
            str(entry.get("normalizedCountryName") or entry.get("country") or "").strip(),
        ]
        cleaned = [p for p in parts if p]
        return ", ".join(cleaned)
    if isinstance(entry, str):
        stripped = entry.strip()
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    formatted = _parse_amazon_location(parsed)
                    if formatted:
                        return formatted
            except ValueError:
                pass
        return stripped
    return ""


def _build_amazon_description(row: dict[str, Any]) -> str:
    sections: list[str] = []
    for key, label in (
        ("description", "Description"),
        ("basic_qualifications", "Basic Qualifications"),
        ("preferred_qualifications", "Preferred Qualifications"),
    ):
        text = html_to_text(row.get(key))
        if text:
            sections.append(f"{label}\n{text}")
    return "\n\n".join(sections)


class AmazonConnector(BaseConnector):
    """Connector for Amazon Jobs (`amazon.jobs/en/search.json`)."""

    connector_type = "amazon"

    def _search_page(
        self, offset: int, limit: int, *, bypass_circuit: bool = False
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "offset": offset,
            "result_limit": limit,
            "sort": self.config.get("sort", "recent"),
        }
        query = self.config.get("query")
        if query:
            params["base_query"] = query
        country = self.config.get("country")
        if country:
            params["country"] = country

        data = self.http_client.get_json(
            _AMAZON_SEARCH_URL, params=params, bypass_circuit=bypass_circuit
        )
        if not isinstance(data, dict):
            raise ConnectorError("Unexpected Amazon search payload type")
        return data

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            data = self._search_page(offset=0, limit=10, bypass_circuit=bypass_circuit)
            jobs = data.get("jobs") or []
            hits = data.get("hits", len(jobs))
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(jobs),
                note=f"Amazon search returned {len(jobs)} sample rows (hits {hits})",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        result_limit = int(self.config.get("result_limit", 100))
        max_pages = int(self.config.get("max_pages", 3))
        results: list[NormalizedJob] = []
        seen_ids: set[str] = set()

        for page_idx in range(max_pages):
            offset = page_idx * result_limit
            data = self._search_page(offset=offset, limit=result_limit)
            rows = data.get("jobs") or []
            if not rows:
                break

            for row in rows:
                ext_id = str(row.get("id_icims") or row.get("id") or "").strip()
                if not ext_id or ext_id in seen_ids:
                    continue
                seen_ids.add(ext_id)

                locs: list[str] = []
                for loc_entry in row.get("locations") or []:
                    parsed = _parse_amazon_location(loc_entry)
                    if parsed:
                        locs.append(parsed)
                if not locs and row.get("normalized_location"):
                    locs.append(str(row["normalized_location"]).strip())
                elif not locs and row.get("location"):
                    locs.append(str(row["location"]).strip())
                locs = dedupe_preserve_order(locs)

                job_path = str(row.get("job_path") or "").strip()
                if job_path.startswith("http"):
                    url = job_path
                elif job_path:
                    url = f"https://www.amazon.jobs{job_path}"
                else:
                    url = f"https://www.amazon.jobs/en/jobs/{ext_id}"

                desc = _build_amazon_description(row)
                team = (
                    str(row.get("job_category") or row.get("business_category") or "").strip()
                    or None
                )
                posted = row.get("posted_date")
                posted_raw = str(posted) if posted else None
                results.append(
                    NormalizedJob(
                        external_id=ext_id,
                        title=str(row.get("title") or "").strip(),
                        location_raw=" | ".join(locs),
                        locations=locs,
                        team=team,
                        url=url,
                        posted_date=posted_raw,
                        posted_at=parse_posted_at(posted_raw),
                        description_text=desc or None,
                        workplace_type=_amazon_workplace_type(row, locs),
                        detail_fetched=bool(desc),
                    )
                )

            if len(rows) < result_limit:
                break

        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        if job.detail_fetched and job.description_text:
            return job
        url = _AMAZON_DETAIL_URL.format(job_id=job.external_id)
        data = self.http_client.get_json(url)
        if not isinstance(data, dict):
            raise ConnectorError(f"Unexpected Amazon detail payload for {job.external_id}")
        row = data.get("job") if isinstance(data.get("job"), dict) else data
        desc = _build_amazon_description(row)
        if desc:
            job.description_text = desc
        detail_locs = [
            _parse_amazon_location(loc) for loc in (row.get("locations") or [])
        ]
        detail_locs = dedupe_preserve_order([loc for loc in detail_locs if loc])
        if detail_locs:
            job.locations = dedupe_preserve_order(job.locations + detail_locs)
            job.location_raw = " | ".join(job.locations)
        detail_wt = _amazon_workplace_type(row, job.locations)
        if detail_wt is not None:
            job.workplace_type = detail_wt
        job.detail_fetched = True
        return job
