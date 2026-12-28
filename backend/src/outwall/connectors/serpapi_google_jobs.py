"""SerpApi official Google Jobs JSON API connector."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from outwall.config import get_settings
from outwall.connectors.base import (
    BaseConnector,
    ConnectorError,
    HealthCheckResult,
    NormalizedJob,
    dedupe_preserve_order,
    html_to_text,
)
from outwall.connectors.dates import parse_posted_at
from outwall.connectors.http_client import PoliteHttpClient

_API_URL = "https://serpapi.com/search.json"
_API_KEY_PARAM_RE = re.compile(r"(?i)(api_key=)[^&\s'\"]+")
_API_KEY_ENCODED_RE = re.compile(r"(?i)(api_key%3d)[^&\s'\"]+")
_DEFAULT_MAX_PAGES = 1
_MIN_MAX_PAGES = 1
_MAX_MAX_PAGES = 10


def _redact_api_key(message: str, api_key: str | None = None) -> str:
    """Defensively redact raw or query-encoded SerpApi keys from error text."""
    cleaned = _API_KEY_PARAM_RE.sub(r"\1[redacted]", message)
    cleaned = _API_KEY_ENCODED_RE.sub(r"\1[redacted]", cleaned)
    secret = (api_key or "").strip()
    if secret:
        cleaned = cleaned.replace(secret, "[redacted]")
        encoded = quote(secret, safe="")
        if encoded and encoded != secret:
            cleaned = cleaned.replace(encoded, "[redacted]")
    return cleaned


def _extract_url(row: dict[str, Any]) -> str:
    apply_options = row.get("apply_options")
    if isinstance(apply_options, list):
        for option in apply_options:
            if not isinstance(option, dict):
                continue
            link = str(option.get("link") or "").strip()
            if link.startswith(("http://", "https://")):
                return link
    share_link = str(row.get("share_link") or "").strip()
    if share_link.startswith(("http://", "https://")):
        return share_link
    return ""


def _is_empty_results_error(error_message: str) -> bool:
    lowered = error_message.lower()
    return "hasn't returned any results" in lowered or "no results" in lowered


class SerpApiGoogleJobsConnector(BaseConnector):
    """Connector backed by SerpApi's official Google Jobs JSON API."""

    connector_type = "serpapi_google_jobs"

    def __init__(
        self,
        company_id: str,
        config: dict[str, Any],
        http_client: PoliteHttpClient,
        *,
        api_key: str | None = None,
    ) -> None:
        super().__init__(company_id=company_id, config=config, http_client=http_client)
        self._api_key = api_key

    def _validate_no_config_secret(self) -> None:
        if any(str(k).strip().lower() == "api_key" for k in self.config):
            raise ConnectorError(
                "Do not store 'api_key' in connector_config_json for "
                "serpapi_google_jobs. Set OUTWALL_SERPAPI_API_KEY in .env instead."
            )

    def _resolve_api_key(self) -> str:
        self._validate_no_config_secret()
        raw = (
            self._api_key
            if self._api_key is not None
            else get_settings().serpapi_api_key
        )
        key = str(raw or "").strip()
        if not key:
            raise ConnectorError(
                "OUTWALL_SERPAPI_API_KEY is not set. Configure "
                "OUTWALL_SERPAPI_API_KEY in .env to enable serpapi_google_jobs "
                f"source '{self.company_id}'."
            )
        return key

    def _query(self) -> str:
        query = str(self.config.get("query") or "").strip()
        if not query:
            raise ConnectorError(
                f"SerpApi Google Jobs query missing in config for {self.company_id}"
            )
        return query

    def _max_pages(self) -> int:
        raw = self.config.get("max_pages", _DEFAULT_MAX_PAGES)
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = _DEFAULT_MAX_PAGES
        return max(_MIN_MAX_PAGES, min(_MAX_MAX_PAGES, value))

    def _company_match_patterns(self) -> list[re.Pattern[str]]:
        raw = self.config.get("company_match")
        aliases: list[str] = []
        if isinstance(raw, str):
            aliases = [part.strip() for part in raw.split(",") if part.strip()]
        elif isinstance(raw, list):
            aliases = [str(item).strip() for item in raw if str(item).strip()]
        return [
            re.compile(rf"(?<!\w){re.escape(alias)}(?!\w)", re.IGNORECASE)
            for alias in aliases
        ]

    @staticmethod
    def _matches_company(row: dict[str, Any], patterns: list[re.Pattern[str]]) -> bool:
        if not patterns:
            return True
        company_name = str(row.get("company_name") or "").strip()
        if not company_name:
            return False
        return any(pattern.search(company_name) for pattern in patterns)

    @staticmethod
    def _normalize_row(row: dict[str, Any]) -> NormalizedJob | None:
        job_id = str(row.get("job_id") or "").strip()
        if not job_id:
            return None

        title = str(row.get("title") or "").strip()
        loc = str(row.get("location") or "").strip()
        locations = dedupe_preserve_order([loc]) if loc else []
        description_text = html_to_text(row.get("description")) or None

        detected = (
            row.get("detected_extensions")
            if isinstance(row.get("detected_extensions"), dict)
            else {}
        )
        posted_raw = str(detected.get("posted_at") or "").strip() or None
        salary_raw = str(detected.get("salary") or "").strip() or None
        workplace_type = (
            "remote" if detected.get("work_from_home") is True else None
        )

        raw_metadata: dict[str, Any] = {"job_id": job_id}
        for key in ("company_name", "via"):
            val = str(row.get(key) or "").strip()
            if val:
                raw_metadata[key] = val

        return NormalizedJob(
            external_id=job_id,
            title=title,
            location_raw=" | ".join(locations),
            locations=locations,
            team=None,
            url=_extract_url(row),
            posted_date=posted_raw,
            posted_at=parse_posted_at(posted_raw),
            description_text=description_text,
            salary_raw=salary_raw,
            workplace_type=workplace_type,
            detail_fetched=True,
            raw_metadata=raw_metadata,
        )

    def _fetch_page(
        self,
        api_key: str,
        *,
        next_page_token: str | None = None,
        bypass_circuit: bool = False,
    ) -> tuple[list[dict[str, Any]], str | None]:
        params: dict[str, Any] = {
            "engine": "google_jobs",
            "q": self._query(),
            "api_key": api_key,
        }
        for opt_key in ("location", "gl", "hl", "chips"):
            val = str(self.config.get(opt_key) or "").strip()
            if val:
                params[opt_key] = val
        if next_page_token:
            params["next_page_token"] = next_page_token

        try:
            payload = self.http_client.get_json(
                _API_URL,
                params=params,
                retry_429=False,
                bypass_circuit=bypass_circuit,
            )
        except ConnectorError as exc:
            raise type(exc)(
                _redact_api_key(str(exc), api_key),
                status_code=exc.status_code,
            ) from None

        if not isinstance(payload, dict):
            raise ConnectorError(
                f"Unexpected SerpApi Google Jobs payload type for {self.company_id}"
            )

        error_val = payload.get("error")
        if isinstance(error_val, str) and error_val.strip():
            err_text = error_val.strip()
            if _is_empty_results_error(err_text):
                return [], None
            raise ConnectorError(
                f"SerpApi Google Jobs error for {self.company_id}: "
                f"{_redact_api_key(err_text, api_key)}"
            )

        raw_jobs = payload.get("jobs_results")
        rows = (
            [row for row in raw_jobs if isinstance(row, dict)]
            if isinstance(raw_jobs, list)
            else []
        )

        pagination = payload.get("serpapi_pagination")
        next_token: str | None = None
        if isinstance(pagination, dict):
            candidate = str(pagination.get("next_page_token") or "").strip()
            if candidate:
                next_token = candidate
        return rows, next_token

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        resolved_key: str | None = None
        try:
            resolved_key = self._resolve_api_key()
            rows, _ = self._fetch_page(resolved_key, bypass_circuit=bypass_circuit)
            patterns = self._company_match_patterns()
            matched = [row for row in rows if self._matches_company(row, patterns)]
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(matched),
                note=(
                    f"SerpApi Google Jobs returned {len(matched)} matching jobs "
                    f"({len(rows)} raw)"
                ),
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=_redact_api_key(str(exc), resolved_key),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        api_key = self._resolve_api_key()
        max_pages = self._max_pages()
        patterns = self._company_match_patterns()

        results: list[NormalizedJob] = []
        seen_ids: set[str] = set()
        seen_tokens: set[str] = set()
        next_token: str | None = None

        for _ in range(max_pages):
            rows, next_token = self._fetch_page(api_key, next_page_token=next_token)
            for row in rows:
                if not self._matches_company(row, patterns):
                    continue
                job = self._normalize_row(row)
                if job is None or job.external_id in seen_ids:
                    continue
                seen_ids.add(job.external_id)
                results.append(job)

            if not next_token or next_token in seen_tokens:
                break
            seen_tokens.add(next_token)

        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        job.detail_fetched = True
        return job
