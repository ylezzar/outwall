"""Eightfold PCSX public careers API connector."""

from __future__ import annotations

from typing import Any, ClassVar
from urllib.parse import urljoin

from outwall.connectors.base import (
    BaseConnector,
    ConnectorError,
    HealthCheckResult,
    NormalizedJob,
    RateLimitError,
    dedupe_preserve_order,
    html_to_text,
    normalize_workplace_type,
)
from outwall.connectors.dates import parse_posted_at

_SEARCH_PATH = "/api/pcsx/search"
_DETAIL_PATH = "/api/pcsx/position_details"
_APPLY_V2_PATH = "/api/apply/v2/jobs"
_VALID_API_MODES = frozenset({"pcsx", "apply_v2"})
_DESCRIPTION_KEYS = ("jobDescription", "jobQualifications", "jobResponsibilities")
_EIGHTFOLD_MIN_INTERVAL_SECONDS = 1.0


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
    if not entries:
        single = row.get("location")
        if isinstance(single, str) and single.strip():
            entries.append(single.strip())
    return dedupe_preserve_order(entries)


def _extract_position(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    root = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    position = root.get("position")
    if isinstance(position, dict):
        return position
    if any(key in root for key in ("id", "name", "jobDescription", "job_description")):
        return root  # type: ignore[return-value]
    return None


class EightfoldConnector(BaseConnector):
    """Connector for Eightfold PCSX public career sites."""

    connector_type = "eightfold"
    detail_fetch_max_workers: ClassVar[int | None] = 1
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

    def _api_mode(self) -> str:
        raw = str(self.config.get("api_mode") or "pcsx").strip().lower()
        if raw not in _VALID_API_MODES:
            valid = ", ".join(sorted(_VALID_API_MODES))
            raise ConnectorError(
                f"Invalid Eightfold api_mode '{raw}' for {self.company_id}. "
                f"Valid modes: {valid}."
            )
        return raw

    def _max_pages(self) -> int:
        try:
            value = int(self.config.get("max_pages", 5))
        except (TypeError, ValueError):
            value = 5
        return max(1, value)

    def _base_url(self) -> str:
        return f"https://{self._host()}"

    def _headers(self) -> dict[str, str]:
        return {
            "Referer": f"{self._base_url()}/careers",
            "Accept-Language": "en-US,en;q=0.9",
        }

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

    def _apply_v2_error(self, exc: ConnectorError, *, resource: str) -> ConnectorError:
        if exc.status_code in {400, 403, 404, 422}:
            return ConnectorError(
                f"Eightfold apply_v2 {resource} request failed (HTTP {exc.status_code}) "
                f"for host '{self._host()}' and domain '{self._domain()}'. Verify "
                "the host, domain, and api_mode match the careers site.",
                status_code=exc.status_code,
            )
        return exc

    def _search_page(
        self, start: int, *, bypass_circuit: bool = False
    ) -> Any:
        if self._api_mode() == "apply_v2":
            params = {
                "domain": self._domain(),
                "query": str(self.config.get("search_text", "")).strip(),
                "location": str(self.config.get("location", "")).strip(),
                "start": start,
                "num": self.PAGE_SIZE,
            }
            try:
                return self.http_client.get_json(
                    f"{self._base_url()}{_APPLY_V2_PATH}",
                    params=params,
                    headers=self._headers(),
                    bypass_circuit=bypass_circuit,
                    min_interval_seconds=_EIGHTFOLD_MIN_INTERVAL_SECONDS,
                )
            except ConnectorError as exc:
                raise self._apply_v2_error(exc, resource="search") from exc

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
                headers=self._headers(),
                bypass_circuit=bypass_circuit,
                min_interval_seconds=_EIGHTFOLD_MIN_INTERVAL_SECONDS,
            )
        except ConnectorError as exc:
            raise self._pcsx_error(exc, resource="search") from exc

    def _parse_search(self, data: Any) -> tuple[list[dict[str, Any]], int]:
        if not isinstance(data, dict):
            raise ConnectorError("Unexpected Eightfold search payload type")
        if self._api_mode() == "apply_v2":
            body = data
        else:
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
        if raw_ts is None:
            raw_ts = row.get("t_update")
        posted_raw = str(raw_ts).strip() if raw_ts is not None else None
        position_url = str(
            row.get("canonicalPositionUrl") or row.get("positionUrl") or ""
        ).strip()
        if position_url:
            url = (
                position_url
                if position_url.startswith("http")
                else urljoin(f"{self._base_url()}/", position_url)
            )
        else:
            url = f"{self._base_url()}/careers/job/{position_id}"
        team = str(row.get("department") or "").strip() or None
        raw_workplace = row.get("workLocationOption")
        if raw_workplace is None:
            raw_workplace = row.get("work_location_option")
        return NormalizedJob(
            external_id=position_id,
            title=str(row.get("name") or "").strip(),
            location_raw=" | ".join(locs),
            locations=locs,
            team=team,
            url=url,
            posted_date=posted_raw,
            posted_at=parse_posted_at(posted_raw),
            workplace_type=normalize_workplace_type(raw_workplace),
            raw_metadata={"position_id": position_id},
        )

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            mode = self._api_mode()
            data = self._search_page(0, bypass_circuit=bypass_circuit)
            rows, count = self._parse_search(data)
            label = "Eightfold apply_v2" if mode == "apply_v2" else "Eightfold"
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(rows),
                note=f"{label} returned {len(rows)} sample rows (total {count})",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        mode = self._api_mode()
        results: list[NormalizedJob] = []
        seen_ids: set[str] = set()
        start = 0

        for page_idx in range(self._max_pages()):
            if mode == "pcsx":
                start = page_idx * self.PAGE_SIZE
            try:
                data = self._search_page(start)
            except RateLimitError:
                if results:
                    break
                raise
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
            if mode == "apply_v2":
                start += len(rows)

        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        mode = self._api_mode()
        position_id = str(
            job.raw_metadata.get("position_id") or job.external_id
        ).strip()
        if not position_id:
            raise ConnectorError(
                f"Eightfold position id missing for {job.external_id}"
            )

        if mode == "apply_v2":
            params = {"domain": self._domain()}
            try:
                data = self.http_client.get_json(
                    f"{self._base_url()}{_APPLY_V2_PATH}/{position_id}",
                    params=params,
                    headers=self._headers(),
                    min_interval_seconds=_EIGHTFOLD_MIN_INTERVAL_SECONDS,
                )
            except ConnectorError as exc:
                raise self._apply_v2_error(exc, resource="detail") from exc
        else:
            params = {
                "position_id": position_id,
                "domain": self._domain(),
                "hl": "en",
            }
            try:
                data = self.http_client.get_json(
                    f"{self._base_url()}{_DETAIL_PATH}",
                    params=params,
                    headers=self._headers(),
                    min_interval_seconds=_EIGHTFOLD_MIN_INTERVAL_SECONDS,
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
            for key in ("job_description", "description"):
                text = html_to_text(position.get(key))
                if text:
                    sections.append(text)
                    break
        if sections:
            job.description_text = "\n\n".join(sections)

        raw_wt = position.get("workLocationOption")
        if raw_wt is None:
            raw_wt = position.get("work_location_option")
        detail_wt = normalize_workplace_type(raw_wt)
        if detail_wt is not None:
            job.workplace_type = detail_wt

        for key in (
            "applyUrl",
            "jobUrl",
            "positionUrl",
            "canonicalPositionUrl",
            "apply_redirect_url",
        ):
            candidate = str(position.get(key) or "").strip()
            if candidate.startswith("http"):
                job.url = candidate
                break

        job.detail_fetched = True
        return job
