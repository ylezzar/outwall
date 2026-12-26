"""Oracle Recruiting Cloud public HCM REST connector."""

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

_LIST_PATH = "/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
_DETAIL_PATH = "/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
_CONFIG_ERROR_STATUSES = frozenset({400, 403, 404, 422})
_LOCATION_KEYS = (
    "Location",
    "location",
    "LocationName",
    "locationName",
    "Name",
    "name",
    "Value",
    "value",
)


def _normalize_host(raw: str) -> str:
    host = raw.strip().lower()
    if "://" in host:
        host = host.split("://", 1)[1]
    return host.split("/", 1)[0].strip()


def _extract_locations(value: Any) -> list[str]:
    entries: list[str] = []
    if isinstance(value, str):
        text = value.strip()
        if text:
            entries.append(text)
    elif isinstance(value, dict):
        for key in _LOCATION_KEYS:
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                entries.append(candidate.strip())
                break
    elif isinstance(value, list):
        for item in value:
            entries.extend(_extract_locations(item))
    return entries


class OracleRecruitingConnector(BaseConnector):
    """Connector for Oracle Recruiting Cloud public career sites."""

    connector_type = "oracle_recruiting"

    def _host(self) -> str:
        host = _normalize_host(str(self.config.get("host", "")))
        if not host:
            raise ConnectorError(
                f"Oracle Recruiting Cloud host missing in config for {self.company_id}"
            )
        return host

    def _site_number(self) -> str:
        site_number = str(self.config.get("site_number", "")).strip()
        if not site_number:
            raise ConnectorError(
                "Oracle Recruiting Cloud site_number missing in config for "
                f"{self.company_id}"
            )
        return site_number

    def _int_config(self, key: str, default: int) -> int:
        try:
            return int(self.config.get(key, default))
        except (TypeError, ValueError):
            return default

    def _limit(self) -> int:
        return max(1, min(self._int_config("limit", 100), 100))

    def _max_pages(self) -> int:
        return max(1, self._int_config("max_pages", 5))

    def _search_text(self) -> str:
        return str(self.config.get("search_text", "")).strip()

    def _job_url(self, requisition_id: str) -> str:
        return (
            f"https://{self._host()}/hcmUI/CandidateExperience/en/sites/"
            f"{self._site_number()}/job/{requisition_id}"
        )

    def _config_error(self, exc: ConnectorError, *, detail: bool) -> ConnectorError:
        if exc.status_code not in _CONFIG_ERROR_STATUSES:
            return exc
        resource = "detail" if detail else "listing"
        return ConnectorError(
            f"Oracle Recruiting Cloud {resource} request failed (HTTP {exc.status_code}) "
            f"for host '{self._host()}' and site_number '{self._site_number()}'. "
            "Verify the host and site number match the career site URL.",
            status_code=exc.status_code,
        )

    def _finder(self, *, limit: int, offset: int) -> str:
        finder = (
            f"findReqs;siteNumber={self._site_number()},limit={limit},offset={offset},"
            "sortBy=POSTING_DATES_DESC"
        )
        search_text = self._search_text()
        if search_text:
            escaped = search_text.replace('"', '\\"')
            finder += f',keyword="{escaped}"'
        return finder

    def _list_page(
        self,
        *,
        offset: int,
        limit: int,
        bypass_circuit: bool = False,
    ) -> Any:
        url = f"https://{self._host()}{_LIST_PATH}"
        params = {
            "onlyData": "true",
            "expand": "requisitionList.secondaryLocations",
            "finder": self._finder(limit=limit, offset=offset),
        }
        try:
            return self.http_client.get_json(
                url,
                params=params,
                headers={"Accept-Language": "en-US,en;q=0.9"},
                bypass_circuit=bypass_circuit,
            )
        except ConnectorError as exc:
            raise self._config_error(exc, detail=False) from exc

    def _parse_page(self, data: Any) -> tuple[list[dict[str, Any]], int]:
        if not isinstance(data, dict):
            raise ConnectorError("Unexpected Oracle Recruiting Cloud list payload type")
        items = data.get("items")
        if not isinstance(items, list) or not items or not isinstance(items[0], dict):
            return [], 0
        first = items[0]
        rows = first.get("requisitionList") or []
        if not isinstance(rows, list):
            raise ConnectorError(
                "Unexpected Oracle Recruiting Cloud requisitionList payload"
            )
        dict_rows = [row for row in rows if isinstance(row, dict)]
        try:
            total = int(first.get("TotalJobsCount"))
        except (TypeError, ValueError):
            total = len(dict_rows)
        return dict_rows, total

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            data = self._list_page(offset=0, limit=5, bypass_circuit=bypass_circuit)
            rows, total = self._parse_page(data)
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(rows),
                note=(
                    f"Oracle Recruiting Cloud returned {len(rows)} sample rows "
                    f"(total {total})"
                ),
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        limit = self._limit()
        max_pages = self._max_pages()
        results: list[NormalizedJob] = []
        seen_ids: set[str] = set()

        for page_idx in range(max_pages):
            offset = page_idx * limit
            data = self._list_page(offset=offset, limit=limit)
            rows, total = self._parse_page(data)
            if not rows:
                break

            new_rows = 0
            for row in rows:
                req_id = str(row.get("Id") or "").strip()
                if not req_id or req_id in seen_ids:
                    continue
                seen_ids.add(req_id)
                new_rows += 1

                locs = dedupe_preserve_order(
                    _extract_locations(row.get("PrimaryLocation"))
                    + _extract_locations(row.get("secondaryLocations"))
                )
                posted_raw = (
                    str(row["PostedDate"]).strip() if row.get("PostedDate") else None
                )
                results.append(
                    NormalizedJob(
                        external_id=req_id,
                        title=str(row.get("Title") or "").strip(),
                        location_raw=" | ".join(locs),
                        locations=locs,
                        url=self._job_url(req_id),
                        posted_date=posted_raw,
                        posted_at=parse_posted_at(posted_raw),
                        workplace_type=normalize_workplace_type(
                            row.get("WorkplaceType")
                        ),
                        raw_metadata={"requisition_id": req_id},
                    )
                )

            if new_rows == 0:
                break
            if offset + len(rows) >= total:
                break

        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        req_id = str(
            job.raw_metadata.get("requisition_id") or job.external_id
        ).strip()
        if not req_id:
            raise ConnectorError(
                f"Oracle Recruiting Cloud requisition id missing for {job.external_id}"
            )

        url = f"https://{self._host()}{_DETAIL_PATH}"
        params = {
            "expand": "all",
            "onlyData": "true",
            "finder": f'ById;Id="{req_id}",siteNumber={self._site_number()}',
        }
        try:
            data = self.http_client.get_json(
                url,
                params=params,
                headers={"Accept-Language": "en-US,en;q=0.9"},
            )
        except ConnectorError as exc:
            raise self._config_error(exc, detail=True) from exc

        if not isinstance(data, dict):
            raise ConnectorError(
                f"Unexpected Oracle Recruiting Cloud detail payload for {job.external_id}"
            )
        items = data.get("items")
        detail = (
            items[0]
            if isinstance(items, list) and items and isinstance(items[0], dict)
            else None
        )
        if detail is None:
            raise ConnectorError(
                f"Oracle Recruiting Cloud detail missing for {job.external_id}"
            )

        detail_locs = dedupe_preserve_order(
            _extract_locations(detail.get("PrimaryLocation"))
            + _extract_locations(detail.get("secondaryLocations"))
            + _extract_locations(detail.get("otherWorkLocations"))
        )
        if detail_locs:
            job.locations = detail_locs
            job.location_raw = " | ".join(detail_locs)

        sections: list[str] = []
        for key in (
            "ExternalDescriptionStr",
            "ExternalQualificationsStr",
            "ExternalResponsibilitiesStr",
        ):
            text = html_to_text(detail.get(key))
            if text:
                sections.append(text)
        if sections:
            job.description_text = "\n\n".join(sections)

        if detail.get("PostedDate") and not job.posted_date:
            posted_raw = str(detail["PostedDate"]).strip()
            job.posted_date = posted_raw
            job.posted_at = parse_posted_at(posted_raw)

        detail_wt = normalize_workplace_type(detail.get("WorkplaceType"))
        if detail_wt is not None:
            job.workplace_type = detail_wt

        external_url = str(
            detail.get("ExternalURL") or detail.get("ExternalUrl") or ""
        ).strip()
        if external_url:
            job.url = external_url

        job.detail_fetched = True
        return job
