"""Eightfold PCSX public careers API connector."""

from __future__ import annotations

from typing import Any
from urllib.parse import urljoin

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

_SEARCH_PATH = "/api/pcsx/search"
_DETAIL_PATH = "/api/pcsx/position_details"
_DESCRIPTION_KEYS = ("jobDescription", "jobQualifications", "jobResponsibilities")


def _normalize_host(raw: str) -> str:
    host = raw.strip().lower()
    if "://" in host:
        host = host.split("://", 1)[1]
    return host.split("/", 1)[0].strip()


def _collect_locations(row: dict[str, Any]) -> list[str]:
    entries: list[str] = []
    for key in ("locations", "standardizedLocations"):
        raw = row.get(key)
        if not isinstance(raw, list):
            continue
        for item in raw:
            if isinstance(item, str) and item.strip():
                entries.append(item.strip())
        if entries:
            break
    return dedupe_preserve_order(entries)


def _extract_position(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    root = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    position = root.get("position")
    if isinstance(position, dict):
        return position
    if any(key in root for key in ("id", "name", "jobDescription")):
        return root  # type: ignore[return-value]
    return None


class EightfoldConnector(BaseConnector):
    """Connector for Eightfold PCSX public career sites."""

    connector_type = "eightfold"
    PAGE_SIZE = 10

    def _host(self) -> str:
        host = _normalize_host(str(self.config.get("host", "")))
        if not host:
            raise ConnectorError(
                f"Eightfold host missing in config for {self.company_id}"
            )
        return host

    def _domain(self) -> str:
        domain = str(self.config.get("domain", "")).strip().lower()
        if not domain:
            raise ConnectorError(
                f"Eightfold domain missing in config for {self.company_id}"
            )
        return domain

    def _max_pages(self) -> int:
        try:
            value = int(self.config.get("max_pages", 5))
        except (TypeError, ValueError):
            value = 5
        return max(1, value)

    def _base_url(self) -> str:
        return f"https://{self._host()}"

    def _pcsx_error(self, exc: ConnectorError, *, resource: str) -> ConnectorError:
        if exc.status_code == 403:
            return ConnectorError(
                f"Eightfold PCSX {resource} request returned HTTP 403 for host "
                f"'{self._host()}' and domain '{self._domain()}'. PCSX search is "
                "unavailable or not enabled for this tenant, or the domain does "
                "not match the career site.",
                status_code=403,
            )
        if exc.status_code in {400, 404, 422}:
            return ConnectorError(
                f"Eightfold PCSX {resource} request failed (HTTP {exc.status_code}) "
                f"for host '{self._host()}' and domain '{self._domain()}'. Verify "
                "the host and domain match the careers site.",
                status_code=exc.status_code,
            )
        return exc

    def _search_page(
        self, start: int, *, bypass_circuit: bool = False
    ) -> Any:
        params = {
            "domain": self._domain(),
            "query": str(self.config.get("search_text", "")).strip(),
            "location": str(self.config.get("location", "")).strip(),
            "sort_by": "timestamp",
            "start": start,
        }
        try:
            return self.http_client.get_json(
                f"{self._base_url()}{_SEARCH_PATH}",
                params=params,
                bypass_circuit=bypass_circuit,
            )
        except ConnectorError as exc:
            raise self._pcsx_error(exc, resource="search") from exc

    def _parse_search(self, data: Any) -> tuple[list[dict[str, Any]], int]:
        if not isinstance(data, dict):
            raise ConnectorError("Unexpected Eightfold search payload type")
        body = data.get("data")
        if not isinstance(body, dict):
            return [], 0
        raw_positions = body.get("positions") or []
        rows = [row for row in raw_positions if isinstance(row, dict)]
        try:
            count = int(body.get("count"))
        except (TypeError, ValueError):
            count = len(rows)
        return rows, count

    def _to_job(self, row: dict[str, Any]) -> NormalizedJob:
        position_id = str(row.get("id") or "").strip()
        locs = _collect_locations(row)
        raw_ts = row.get("postedTs")
        if raw_ts is None:
            raw_ts = row.get("t_create")
        posted_raw = str(raw_ts).strip() if raw_ts is not None else None
        position_url = str(row.get("positionUrl") or "").strip()
        if position_url:
            url = (
                position_url
                if position_url.startswith("http")
                else urljoin(f"{self._base_url()}/", position_url)
            )
        else:
            url = f"{self._base_url()}/careers/job/{position_id}"
        team = str(row.get("department") or "").strip() or None
        return NormalizedJob(
            external_id=position_id,
            title=str(row.get("name") or "").strip(),
            location_raw=" | ".join(locs),
            locations=locs,
            team=team,
            url=url,
            posted_date=posted_raw,
            posted_at=parse_posted_at(posted_raw),
            workplace_type=normalize_workplace_type(row.get("workLocationOption")),
            raw_metadata={"position_id": position_id},
        )

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            data = self._search_page(0, bypass_circuit=bypass_circuit)
            rows, count = self._parse_search(data)
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(rows),
                note=f"Eightfold returned {len(rows)} sample rows (total {count})",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        results: list[NormalizedJob] = []
        seen_ids: set[str] = set()

        for page_idx in range(self._max_pages()):
            start = page_idx * self.PAGE_SIZE
            data = self._search_page(start)
            rows, count = self._parse_search(data)
            if not rows:
                break

            new_rows = 0
            for row in rows:
                position_id = str(row.get("id") or "").strip()
                if not position_id or position_id in seen_ids:
                    continue
                seen_ids.add(position_id)
                new_rows += 1
                results.append(self._to_job(row))

            if new_rows == 0:
                break
            if start + len(rows) >= count:
                break

        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        position_id = str(
            job.raw_metadata.get("position_id") or job.external_id
        ).strip()
        if not position_id:
            raise ConnectorError(
                f"Eightfold position id missing for {job.external_id}"
            )

        params = {
            "position_id": position_id,
            "domain": self._domain(),
            "hl": "en",
        }
        try:
            data = self.http_client.get_json(
                f"{self._base_url()}{_DETAIL_PATH}", params=params
            )
        except ConnectorError as exc:
            raise self._pcsx_error(exc, resource="detail") from exc

        position = _extract_position(data)
        if position is None:
            raise ConnectorError(
                f"Eightfold position details missing for {job.external_id}"
            )

        detail_locs = _collect_locations(position)
        if detail_locs:
            job.locations = detail_locs
            job.location_raw = " | ".join(detail_locs)

        sections: list[str] = []
        for key in _DESCRIPTION_KEYS:
            text = html_to_text(position.get(key))
            if text:
                sections.append(text)
        if not sections:
            text = html_to_text(position.get("description"))
            if text:
                sections.append(text)
        if sections:
            job.description_text = "\n\n".join(sections)

        detail_wt = normalize_workplace_type(position.get("workLocationOption"))
        if detail_wt is not None:
            job.workplace_type = detail_wt

        for key in ("applyUrl", "jobUrl", "positionUrl"):
            candidate = str(position.get(key) or "").strip()
            if candidate.startswith("http"):
                job.url = candidate
                break

        job.detail_fetched = True
        return job
