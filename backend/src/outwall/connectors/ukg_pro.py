"""UKG Pro Recruiting (UltiPro) public job board connector."""

from __future__ import annotations

import json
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

_CONFIG_ERROR_STATUSES = frozenset({400, 403, 404, 422})
_DETAIL_MARKER = "CandidateOpportunityDetail("


def _normalize_host(raw: str) -> str:
    host = raw.strip().lower()
    if "://" in host:
        host = host.split("://", 1)[1]
    return host.split("/", 1)[0].strip()


def _extract_locations(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    entries: list[str] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        localized = str(item.get("LocalizedName") or "").strip()
        if localized:
            entries.append(localized)
            continue
        addr = item.get("Address")
        if isinstance(addr, dict):
            city = str(addr.get("City") or "").strip()
            state_obj = addr.get("State")
            state = (
                str(state_obj.get("Code") or state_obj.get("Name") or "").strip()
                if isinstance(state_obj, dict)
                else str(state_obj or "").strip()
            )
            country_obj = addr.get("Country")
            country = (
                str(country_obj.get("Name") or country_obj.get("Code") or "").strip()
                if isinstance(country_obj, dict)
                else str(country_obj or "").strip()
            )
            parts = [p for p in (city, state, country) if p]
            if parts:
                entries.append(", ".join(parts))
    return dedupe_preserve_order(entries)


def _format_salary(detail: dict[str, Any]) -> str | None:
    pay_range = str(detail.get("PayRange") or "").strip()
    if pay_range:
        currency = str(
            detail.get("PayRangeCurrencyCode")
            or detail.get("CompensationCurrencyCode")
            or ""
        ).strip().upper()
        if currency and currency not in pay_range:
            return f"{pay_range} {currency}".strip()
        return pay_range

    low = detail.get("CompensationAnnualMinimum")
    high = detail.get("CompensationAnnualMaximum")
    if low is None and high is None:
        return None
    currency = str(
        detail.get("CompensationCurrencyCode")
        or detail.get("CompensationCurrency")
        or ""
    ).strip().upper()
    if low is not None and high is not None:
        span = f"{low:,.0f} - {high:,.0f}" if _is_num(low) and _is_num(high) else f"{low} - {high}"
    elif low is not None:
        span = f"{low:,.0f}" if _is_num(low) else str(low)
    else:
        span = f"{high:,.0f}" if _is_num(high) else str(high)
    return f"{span} {currency}".strip()


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _decode_detail_json(html_text: str) -> dict[str, Any] | None:
    marker_idx = html_text.find(_DETAIL_MARKER)
    if marker_idx == -1:
        return None
    brace_idx = html_text.find("{", marker_idx)
    if brace_idx == -1:
        return None
    try:
        decoded, _ = json.JSONDecoder().raw_decode(html_text, brace_idx)
    except json.JSONDecodeError:
        return None
    return decoded if isinstance(decoded, dict) else None


class UkgProConnector(BaseConnector):
    """Connector for UKG Pro Recruiting (UltiPro) public job boards."""

    connector_type = "ukg_pro"

    def _host(self) -> str:
        host = _normalize_host(str(self.config.get("host", "")))
        if not host:
            raise ConnectorError(f"UKG Pro host missing in config for {self.company_id}")
        return host

    def _tenant(self) -> str:
        tenant = str(self.config.get("tenant", "")).strip()
        if not tenant:
            raise ConnectorError(f"UKG Pro tenant missing in config for {self.company_id}")
        return tenant

    def _board_id(self) -> str:
        board_id = str(self.config.get("board_id", "")).strip()
        if not board_id:
            raise ConnectorError(
                f"UKG Pro board_id missing in config for {self.company_id}"
            )
        return board_id

    def _int_config(self, key: str, default: int) -> int:
        try:
            return int(self.config.get(key, default))
        except (TypeError, ValueError):
            return default

    def _limit(self) -> int:
        return max(1, min(self._int_config("limit", 50), 100))

    def _max_pages(self) -> int:
        return max(1, self._int_config("max_pages", 5))

    def _search_text(self) -> str:
        return str(self.config.get("search_text", "")).strip()

    def _board_base_url(self) -> str:
        return f"https://{self._host()}/{self._tenant()}/JobBoard/{self._board_id()}"

    def _detail_url(self, opportunity_id: str) -> str:
        return f"{self._board_base_url()}/OpportunityDetail?opportunityId={opportunity_id}"

    def _config_error(self, exc: ConnectorError, *, resource: str) -> ConnectorError:
        if exc.status_code not in _CONFIG_ERROR_STATUSES:
            return exc
        return ConnectorError(
            f"UKG Pro {resource} request failed (HTTP {exc.status_code}) for host "
            f"'{self._host()}', tenant '{self._tenant()}', and board_id "
            f"'{self._board_id()}'. Verify those values match the JobBoard URL.",
            status_code=exc.status_code,
        )

    def _search_page(
        self, *, top: int, skip: int, bypass_circuit: bool = False
    ) -> tuple[list[dict[str, Any]], int]:
        url = f"{self._board_base_url()}/JobBoardView/LoadSearchResults"
        body = {
            "opportunitySearch": {
                "Top": top,
                "Skip": skip,
                "QueryString": self._search_text(),
                "OrderBy": [],
                "Filters": [],
            },
            "matchCriteria": {},
        }
        try:
            data = self.http_client.post_json(
                url,
                json_body=body,
                bypass_circuit=bypass_circuit,
            )
        except ConnectorError as exc:
            raise self._config_error(exc, resource="listing") from exc

        if not isinstance(data, dict):
            raise ConnectorError("Unexpected UKG Pro search payload type")
        raw_opps = data.get("opportunities") or []
        if not isinstance(raw_opps, list):
            raise ConnectorError("Unexpected UKG Pro opportunities payload")
        rows = [row for row in raw_opps if isinstance(row, dict)]
        try:
            total = int(data.get("totalCount"))
        except (TypeError, ValueError):
            total = len(rows)
        return rows, total

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            rows, total = self._search_page(top=5, skip=0, bypass_circuit=bypass_circuit)
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(rows),
                note=f"UKG Pro returned {len(rows)} sample rows (total {total})",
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
            skip = page_idx * limit
            rows, total = self._search_page(top=limit, skip=skip)
            if not rows:
                break

            new_rows = 0
            for row in rows:
                opp_id = str(row.get("Id") or "").strip()
                if not opp_id or opp_id in seen_ids:
                    continue
                seen_ids.add(opp_id)
                new_rows += 1

                locs = _extract_locations(row.get("Locations"))
                posted_raw = (
                    str(row["PostedDate"]).strip() if row.get("PostedDate") else None
                )
                brief = html_to_text(row.get("BriefDescription")) or None
                results.append(
                    NormalizedJob(
                        external_id=opp_id,
                        title=str(row.get("Title") or "").strip(),
                        location_raw=" | ".join(locs),
                        locations=locs,
                        team=str(row.get("JobCategoryName") or "").strip() or None,
                        url=self._detail_url(opp_id),
                        posted_date=posted_raw,
                        posted_at=parse_posted_at(posted_raw),
                        description_text=brief,
                        workplace_type=normalize_workplace_type(row.get("JobLocationType")),
                        detail_fetched=False,
                        raw_metadata={"opportunity_id": opp_id},
                    )
                )

            if new_rows == 0 or skip + len(rows) >= total:
                break

        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        opp_id = str(job.raw_metadata.get("opportunity_id") or job.external_id).strip()
        if not opp_id:
            raise ConnectorError(f"UKG Pro opportunity id missing for {job.external_id}")

        url = self._detail_url(opp_id)
        try:
            html_text = self.http_client.get_text(url, headers={"Accept": "text/html"})
        except ConnectorError as exc:
            raise self._config_error(exc, resource="detail") from exc

        detail = _decode_detail_json(html_text)
        if detail is None:
            if job.description_text:
                job.detail_fetched = True
                return job
            raise ConnectorError(
                f"UKG Pro detail object missing for opportunity '{opp_id}' "
                "and no BriefDescription fallback is available."
            )

        desc = html_to_text(detail.get("Description"))
        if desc:
            job.description_text = desc

        detail_locs = _extract_locations(detail.get("Locations"))
        if detail_locs:
            merged = dedupe_preserve_order(detail_locs + job.locations)
            job.locations = merged
            job.location_raw = " | ".join(merged)

        if detail.get("PostedDate"):
            posted_raw = str(detail["PostedDate"]).strip()
            job.posted_date = posted_raw
            parsed_dt = parse_posted_at(posted_raw)
            if parsed_dt is not None:
                job.posted_at = parsed_dt

        detail_wt = normalize_workplace_type(detail.get("JobLocationType"))
        if detail_wt is not None:
            job.workplace_type = detail_wt

        salary = _format_salary(detail)
        if salary:
            job.salary_raw = salary

        job.detail_fetched = True
        return job
