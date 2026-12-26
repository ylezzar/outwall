"""Rippling ATS public job board connector."""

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
    normalize_workplace_type,
)
from outwall.connectors.dates import parse_posted_at

_API_BASE = "https://api.rippling.com/platform/api/ats"
_CONFIG_ERROR_STATUSES = frozenset({400, 403, 404, 422})


def _format_location(loc: Any) -> tuple[str | None, WorkplaceType | None]:
    if isinstance(loc, str):
        text = loc.strip()
        return (text or None, None)
    if not isinstance(loc, dict):
        return (None, None)

    wt = normalize_workplace_type(loc.get("workplaceType"))
    name = str(loc.get("name") or "").strip()
    if name:
        return (name, wt)
    parts = [
        str(loc.get(key) or "").strip()
        for key in ("city", "state", "country")
        if str(loc.get(key) or "").strip()
    ]
    return (", ".join(parts) or None, wt)


def _merge_workplace_types(observed: set[WorkplaceType]) -> WorkplaceType | None:
    if not observed:
        return None
    if len(observed) == 1:
        return next(iter(observed))
    return None


def _extract_department(raw: Any) -> str | None:
    if isinstance(raw, dict):
        for key in ("displayName", "name"):
            value = str(raw.get(key) or "").strip()
            if value:
                return value
        return None
    if isinstance(raw, str):
        return raw.strip() or None
    return None


def _format_pay_range(details: Any) -> str | None:
    if not isinstance(details, list) or not details:
        return None
    formatted: list[str] = []
    for entry in details:
        if not isinstance(entry, dict):
            continue
        low = entry.get("rangeStart")
        if low is None:
            low = entry.get("min")
        high = entry.get("rangeEnd")
        if high is None:
            high = entry.get("max")
        currency = str(entry.get("currency") or "").strip().upper()
        freq = str(entry.get("frequency") or "").strip().lower()
        if low is None and high is None:
            continue
        if low is not None and high is not None:
            if _is_num(low) and _is_num(high):
                span = f"{low:,.0f} - {high:,.0f}"
            else:
                span = f"{low} - {high}"
        elif low is not None:
            span = f"{low:,.0f}" if _is_num(low) else str(low)
        else:
            span = f"{high:,.0f}" if _is_num(high) else str(high)
        label = " ".join(part for part in (span, currency) if part)
        if freq:
            label = f"{label} ({freq})"
        formatted.append(label)
    return "; ".join(formatted) or None


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class RipplingConnector(BaseConnector):
    """Connector for Rippling public ATS boards."""

    connector_type = "rippling"

    def _slug(self) -> str:
        slug = str(self.config.get("slug", "")).strip()
        if not slug:
            raise ConnectorError(f"Rippling slug missing in config for {self.company_id}")
        return slug

    def _int_config(self, key: str, default: int) -> int:
        try:
            return int(self.config.get(key, default))
        except (TypeError, ValueError):
            return default

    def _page_size(self) -> int:
        return max(1, min(self._int_config("page_size", 100), 100))

    def _max_pages(self) -> int:
        return max(1, self._int_config("max_pages", 5))

    def _config_error(self, exc: ConnectorError, *, resource: str) -> ConnectorError:
        if exc.status_code not in _CONFIG_ERROR_STATUSES:
            return exc
        return ConnectorError(
            f"Rippling {resource} request failed (HTTP {exc.status_code}) for slug "
            f"'{self._slug()}'. Verify the board slug matches ats.rippling.com/<slug>.",
            status_code=exc.status_code,
        )

    def _list_page(
        self, page: int, page_size: int, *, bypass_circuit: bool = False
    ) -> Any:
        url = f"{_API_BASE}/v2/board/{self._slug()}/jobs"
        try:
            return self.http_client.get_json(
                url,
                params={"page": page, "pageSize": page_size},
                bypass_circuit=bypass_circuit,
            )
        except ConnectorError as exc:
            raise self._config_error(exc, resource="listing") from exc

    def _parse_page(self, payload: Any) -> tuple[list[dict[str, Any]], int, int]:
        if isinstance(payload, list):
            rows = [row for row in payload if isinstance(row, dict)]
            return rows, len(rows), 1
        if not isinstance(payload, dict):
            raise ConnectorError("Unexpected Rippling list payload type")
        raw_items = payload.get("items") or []
        if not isinstance(raw_items, list):
            raise ConnectorError("Unexpected Rippling items payload")
        rows = [row for row in raw_items if isinstance(row, dict)]
        try:
            total_items = int(payload.get("totalItems"))
        except (TypeError, ValueError):
            total_items = len(rows)
        try:
            total_pages = int(payload.get("totalPages"))
        except (TypeError, ValueError):
            total_pages = 1
        return rows, total_items, total_pages

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            data = self._list_page(0, 5, bypass_circuit=bypass_circuit)
            rows, total_items, _ = self._parse_page(data)
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(rows),
                note=f"Rippling returned {len(rows)} sample rows (total {total_items})",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        page_size = self._page_size()
        max_pages = self._max_pages()
        by_id: dict[str, NormalizedJob] = {}
        workplaces_by_id: dict[str, set[WorkplaceType]] = {}

        for page_idx in range(max_pages):
            data = self._list_page(page_idx, page_size)
            rows, _, total_pages = self._parse_page(data)
            if not rows:
                break

            for row in rows:
                job_id = str(row.get("id") or row.get("uuid") or "").strip()
                if not job_id:
                    continue

                locs: list[str] = []
                wt_seen = workplaces_by_id.setdefault(job_id, set())
                row_wt = normalize_workplace_type(row.get("workplaceType"))
                if row_wt is not None:
                    wt_seen.add(row_wt)

                raw_locs = row.get("locations")
                if isinstance(raw_locs, list):
                    for loc in raw_locs:
                        text, loc_wt = _format_location(loc)
                        if text:
                            locs.append(text)
                        if loc_wt is not None:
                            wt_seen.add(loc_wt)

                existing = by_id.get(job_id)
                if existing is not None:
                    merged_locs = dedupe_preserve_order(existing.locations + locs)
                    existing.locations = merged_locs
                    existing.location_raw = " | ".join(merged_locs)
                    existing.workplace_type = _merge_workplace_types(wt_seen)
                    continue

                deduped_locs = dedupe_preserve_order(locs)
                url = str(row.get("url") or "").strip() or (
                    f"https://ats.rippling.com/{self._slug()}/jobs/{job_id}"
                )
                by_id[job_id] = NormalizedJob(
                    external_id=job_id,
                    title=str(row.get("name") or row.get("title") or "").strip(),
                    location_raw=" | ".join(deduped_locs),
                    locations=deduped_locs,
                    team=_extract_department(row.get("department")),
                    url=url,
                    workplace_type=_merge_workplace_types(wt_seen),
                    raw_metadata={"job_id": job_id},
                )

            if page_idx + 1 >= total_pages:
                break

        return list(by_id.values())

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        job_id = str(job.raw_metadata.get("job_id") or job.external_id).strip()
        if not job_id:
            raise ConnectorError(f"Rippling job id missing for {job.external_id}")

        url = f"{_API_BASE}/v1/board/{self._slug()}/jobs/{job_id}"
        try:
            detail = self.http_client.get_json(url)
        except ConnectorError as exc:
            raise self._config_error(exc, resource="detail") from exc

        if not isinstance(detail, dict):
            raise ConnectorError(f"Unexpected Rippling detail payload for {job.external_id}")

        raw_desc = detail.get("description")
        sections: list[str] = []
        if isinstance(raw_desc, dict):
            for key in ("company", "role"):
                text = html_to_text(raw_desc.get(key))
                if text:
                    sections.append(text)
        elif isinstance(raw_desc, str):
            text = html_to_text(raw_desc)
            if text:
                sections.append(text)
        if sections:
            job.description_text = "\n\n".join(sections)

        created_on = detail.get("createdOn")
        if created_on:
            posted_raw = str(created_on).strip()
            job.posted_date = posted_raw
            job.posted_at = parse_posted_at(posted_raw)

        extra_locs: list[str] = []
        raw_work_locs = detail.get("workLocations")
        if isinstance(raw_work_locs, list):
            for loc in raw_work_locs:
                text, _ = _format_location(loc)
                if text:
                    extra_locs.append(text)
        if extra_locs:
            merged = dedupe_preserve_order(job.locations + extra_locs)
            job.locations = merged
            job.location_raw = " | ".join(merged)

        pay_text = _format_pay_range(detail.get("payRangeDetails"))
        if pay_text:
            job.salary_raw = pay_text

        detail_url = str(detail.get("url") or "").strip()
        if detail_url.startswith("http"):
            job.url = detail_url

        if not job.team:
            job.team = _extract_department(detail.get("department"))

        job.detail_fetched = True
        return job
