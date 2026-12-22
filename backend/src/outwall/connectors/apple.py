"""Apple Jobs public API connector."""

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

_APPLE_SEARCH_URL = "https://jobs.apple.com/api/v1/search"
_APPLE_DETAIL_URL = "https://jobs.apple.com/api/v1/jobDetails/{position_id}"


def _format_apple_location(loc_obj: dict[str, Any]) -> str:
    city_or_name = (loc_obj.get("name") or loc_obj.get("city") or "").strip()
    state = (loc_obj.get("stateProvince") or "").strip()
    country = (loc_obj.get("countryName") or "").strip()
    parts = dedupe_preserve_order([p for p in (city_or_name, state, country) if p])
    return ", ".join(parts)


class AppleConnector(BaseConnector):
    """Connector for Apple Jobs (`jobs.apple.com/api/v1`)."""

    connector_type = "apple"

    def _locale(self) -> str:
        return str(self.config.get("locale", "en-us"))

    def _queries(self) -> list[str]:
        queries = self.config.get("queries")
        if isinstance(queries, list) and queries:
            return [str(q) for q in queries]
        single = self.config.get("query")
        return [str(single)] if single else [""]

    def _search_page(
        self, query: str, page: int, *, bypass_circuit: bool = False
    ) -> dict[str, Any]:
        filters = dict(self.config.get("filters") or {})
        filters.setdefault(
            "range",
            {"standardWeeklyHours": {"start": None, "end": None}},
        )
        payload = {
            "query": query,
            "filters": filters,
            "page": page,
            "locale": self._locale(),
            "sort": self.config.get("sort", ""),
            "format": {
                "longDate": "MMMM D, YYYY",
                "mediumDate": "MMM D, YYYY",
            },
        }
        data = self.http_client.post_json(
            _APPLE_SEARCH_URL, json_body=payload, bypass_circuit=bypass_circuit
        )
        if not isinstance(data, dict):
            raise ConnectorError("Unexpected Apple search payload type")
        return data

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            query = self._queries()[0]
            data = self._search_page(query, 1, bypass_circuit=bypass_circuit)
            res = data.get("res") if isinstance(data.get("res"), dict) else data
            rows = res.get("searchResults") or []
            total = res.get("totalRecords", len(rows))
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(rows),
                note=f"Apple search returned {len(rows)} sample rows (total {total})",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        max_pages = int(self.config.get("max_pages", 3))
        locale = self._locale()
        merged: dict[str, NormalizedJob] = {}

        for query in self._queries():
            for page in range(1, max_pages + 1):
                data = self._search_page(query, page)
                res = data.get("res") if isinstance(data.get("res"), dict) else data
                rows = res.get("searchResults") or []
                if not rows:
                    break

                for row in rows:
                    pos_id = str(row.get("positionId") or row.get("id") or "").strip()
                    if not pos_id:
                        continue
                    title = str(row.get("postingTitle") or row.get("title") or "").strip()
                    team_obj = row.get("team")
                    if isinstance(team_obj, dict):
                        team = str(team_obj.get("teamName") or "").strip() or None
                    else:
                        team = str(team_obj).strip() if team_obj else None

                    row_locs: list[str] = []
                    for loc_obj in row.get("locations") or []:
                        if isinstance(loc_obj, dict):
                            formatted = _format_apple_location(loc_obj)
                            if formatted:
                                row_locs.append(formatted)
                        elif isinstance(loc_obj, str) and loc_obj.strip():
                            row_locs.append(loc_obj.strip())

                    posted_date = row.get("postingDate") or row.get("postDateInGMT")
                    posted_raw = str(posted_date) if posted_date else None
                    slug = str(row.get("transformedPostingTitle") or "").strip()
                    url = (
                        f"https://jobs.apple.com/{locale}/details/{pos_id}/{slug}"
                        if slug
                        else f"https://jobs.apple.com/{locale}/details/{pos_id}"
                    )

                    if pos_id in merged:
                        existing = merged[pos_id]
                        existing.locations = dedupe_preserve_order(existing.locations + row_locs)
                        existing.location_raw = " | ".join(existing.locations)
                        if row.get("homeOffice") is True:
                            existing.workplace_type = "remote"
                    else:
                        locs = dedupe_preserve_order(row_locs)
                        merged[pos_id] = NormalizedJob(
                            external_id=pos_id,
                            title=title,
                            location_raw=" | ".join(locs),
                            locations=locs,
                            team=team,
                            url=url,
                            posted_date=posted_raw,
                            posted_at=parse_posted_at(posted_raw),
                            workplace_type="remote" if row.get("homeOffice") is True else None,
                            raw_metadata={"locale": locale},
                        )

        return list(merged.values())

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        locale = str(job.raw_metadata.get("locale") or self._locale())
        url = _APPLE_DETAIL_URL.format(position_id=job.external_id)
        data = self.http_client.get_json(url, params={"locale": locale})
        if not isinstance(data, dict):
            raise ConnectorError(f"Unexpected Apple detail payload for {job.external_id}")
        res = data.get("res") if isinstance(data.get("res"), dict) else data

        detail_locs: list[str] = []
        for loc_obj in res.get("locations") or []:
            if isinstance(loc_obj, dict):
                formatted = _format_apple_location(loc_obj)
                if formatted:
                    detail_locs.append(formatted)
            elif isinstance(loc_obj, str) and loc_obj.strip():
                detail_locs.append(loc_obj.strip())

        if detail_locs:
            job.locations = dedupe_preserve_order(job.locations + detail_locs)
            job.location_raw = " | ".join(job.locations)

        if res.get("homeOffice") is True:
            job.workplace_type = "remote"

        sections: list[str] = []
        field_labels = [
            ("jobSummary", "Summary"),
            ("description", "Description"),
            ("keyQualifications", "Key Qualifications"),
            ("educationAndExperience", "Education & Experience"),
            ("additionalRequirements", "Additional Requirements"),
        ]
        for field_name, heading in field_labels:
            text = html_to_text(res.get(field_name))
            if text:
                sections.append(f"{heading}\n{text}")

        pay_parts: list[str] = []
        for pay_field in ("payAndBenefits", "payAndBenefitsText", "footer"):
            pay_text = html_to_text(res.get(pay_field))
            if pay_text and pay_text not in pay_parts:
                pay_parts.append(pay_text)
        if pay_parts:
            joined_pay = "\n".join(pay_parts)
            sections.append(f"Pay & Benefits\n{joined_pay}")
            job.salary_raw = joined_pay[:255]

        job.description_text = "\n\n".join(sections) if sections else job.description_text
        job.detail_fetched = True
        return job
