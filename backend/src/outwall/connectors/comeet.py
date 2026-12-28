"""Comeet Careers API v2.0 public positions connector."""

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

_API_BASE = "https://www.comeet.co/careers-api/2.0/company"
_CONFIG_ERROR_STATUSES = frozenset({400, 401, 403, 404, 422})


def _mask_token(message: str, token: str) -> str:
    if not token:
        return message
    return message.replace(token, "[redacted]")


def _extract_location(row: dict[str, Any]) -> tuple[list[str], bool]:
    loc = row.get("location")
    if not isinstance(loc, dict):
        return [], False
    is_remote = loc.get("is_remote") is True
    name = str(loc.get("name") or "").strip()
    if name:
        return dedupe_preserve_order([name]), is_remote
    parts = [
        str(loc.get(key) or "").strip()
        for key in ("city", "state", "country")
        if str(loc.get(key) or "").strip()
    ]
    if parts:
        return dedupe_preserve_order([", ".join(parts)]), is_remote
    return [], is_remote


def _extract_description(row: dict[str, Any]) -> str | None:
    raw_details = row.get("details")
    if not isinstance(raw_details, list):
        return None
    sections: list[str] = []
    for section in raw_details:
        if not isinstance(section, dict):
            continue
        heading = str(section.get("name") or "").strip()
        body = html_to_text(section.get("value"))
        if not body:
            continue
        if heading:
            sections.append(f"{heading}\n{body}")
        else:
            sections.append(body)
    return "\n\n".join(sections) or None


def _extract_url(row: dict[str, Any]) -> str:
    for key in (
        "url_active_page",
        "url_comeet_hosted_page",
        "url_recruit_hosted_page",
        "url_detected_page",
    ):
        candidate = str(row.get(key) or "").strip()
        if candidate.startswith("http"):
            return candidate
    return ""


class ComeetConnector(BaseConnector):
    """Connector for Comeet public Careers API v2.0 job feeds."""

    connector_type = "comeet"

    def _company_uid(self) -> str:
        uid = str(self.config.get("company_uid", "")).strip()
        if not uid:
            raise ConnectorError(
                f"Comeet company_uid missing in config for {self.company_id}"
            )
        return uid

    def _token(self) -> str:
        token = str(self.config.get("token", "")).strip()
        if not token:
            raise ConnectorError(f"Comeet token missing in config for {self.company_id}")
        return token

    def _safe_error(self, exc: ConnectorError, token: str) -> ConnectorError:
        uid = self._company_uid()
        if exc.status_code in _CONFIG_ERROR_STATUSES:
            return ConnectorError(
                f"Comeet positions request failed (HTTP {exc.status_code}) for "
                f"company_uid '{uid}'. Verify both company_uid and token match the "
                "public Comeet career board.",
                status_code=exc.status_code,
            )
        return ConnectorError(
            _mask_token(str(exc), token),
            status_code=exc.status_code,
        )

    def _fetch_positions(self, *, bypass_circuit: bool = False) -> list[dict[str, Any]]:
        uid = self._company_uid()
        token = self._token()
        url = f"{_API_BASE}/{uid}/positions"
        try:
            payload = self.http_client.get_json(
                url,
                params={"token": token, "details": "true"},
                bypass_circuit=bypass_circuit,
            )
        except ConnectorError as exc:
            raise self._safe_error(exc, token) from exc

        if not isinstance(payload, list):
            raise ConnectorError(
                f"Unexpected Comeet positions payload type for company_uid '{uid}'"
            )
        return [row for row in payload if isinstance(row, dict)]

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            rows = self._fetch_positions(bypass_circuit=bypass_circuit)
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(rows),
                note=f"Comeet returned {len(rows)} positions",
            )
        except Exception as exc:
            token = str(self.config.get("token") or "").strip()
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=_mask_token(str(exc), token),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        rows = self._fetch_positions()
        results: list[NormalizedJob] = []
        seen_ids: set[str] = set()

        for row in rows:
            uid = str(row.get("uid") or "").strip()
            if not uid or uid in seen_ids:
                continue
            seen_ids.add(uid)

            locs, is_remote = _extract_location(row)
            workplace = normalize_workplace_type(row.get("workplace_type"))
            if workplace is None and is_remote:
                workplace = "remote"

            posted_raw = (
                str(row["time_updated"]).strip() if row.get("time_updated") else None
            )
            department = str(row.get("department") or "").strip() or None
            results.append(
                NormalizedJob(
                    external_id=uid,
                    title=str(row.get("name") or "").strip(),
                    location_raw=" | ".join(locs),
                    locations=locs,
                    team=department,
                    url=_extract_url(row),
                    posted_date=posted_raw,
                    posted_at=parse_posted_at(posted_raw),
                    description_text=_extract_description(row),
                    workplace_type=workplace,
                    detail_fetched=True,
                    raw_metadata={"uid": uid},
                )
            )

        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        job.detail_fetched = True
        return job
