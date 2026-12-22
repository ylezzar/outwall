"""Workday CXS public career portal connector."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, ClassVar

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


class WorkdayConnector(BaseConnector):
    """Connector for Workday CXS JSON career portals."""

    connector_type = "workday"
    detail_fetch_max_workers: ClassVar[int | None] = 1

    def _base_host(self) -> str:
        tenant = self._tenant()
        wd_instance = str(self.config.get("wd_instance", "wd5")).strip()
        configured_host = str(self.config.get("host", "")).strip().lower()
        if configured_host:
            return f"https://{configured_host}"
        # DNS host labels cannot hold underscores; Workday tenants can.
        host_label = tenant.replace("_", "-")
        return f"https://{host_label}.{wd_instance}.myworkdayjobs.com"

    def _tenant(self) -> str:
        tenant = str(self.config.get("tenant", "")).strip()
        if not tenant:
            raise ConnectorError(f"Workday tenant missing in config for {self.company_id}")
        return tenant

    def _site(self) -> str:
        site = str(self.config.get("site", "")).strip()
        if not site:
            raise ConnectorError(f"Workday site missing in config for {self.company_id}")
        return site

    def _public_site_base(self) -> str:
        base_host = self._base_host()
        if base_host.endswith(".myworkdaysite.com"):
            return f"{base_host}/en-US/recruiting/{self._tenant()}/{self._site()}"
        return f"{base_host}/en-US/{self._site()}"

    def _config_error(self, exc: ConnectorError) -> ConnectorError:
        if exc.status_code not in {404, 422}:
            return exc
        wd_instance = str(self.config.get("wd_instance", "wd5")).strip()
        return ConnectorError(
            f"Workday rejected the request (HTTP {exc.status_code}) for tenant "
            f"'{self._tenant()}', wd_instance '{wd_instance}', site '{self._site()}'. "
            "Verify these values match the career site URL.",
            status_code=exc.status_code,
        )

    def _jobs_url(self) -> str:
        tenant = self._tenant()
        return f"{self._base_host()}/wday/cxs/{tenant}/{self._site()}/jobs"

    def _detail_url(self, external_path: str) -> str:
        tenant = self._tenant()
        path = external_path if external_path.startswith("/") else f"/{external_path}"
        return f"{self._base_host()}/wday/cxs/{tenant}/{self._site()}{path}"

    def _workday_headers(self) -> dict[str, str]:
        base_host = self._base_host()
        return {
            "Origin": base_host,
            "Referer": self._public_site_base(),
            "Accept-Language": "en-US,en;q=0.9",
        }

    def _list_page(
        self,
        offset: int,
        limit: int,
        *,
        retry_429: bool = False,
        bypass_circuit: bool = False,
    ) -> dict[str, Any]:
        payload = {
            "appliedFacets": self.config.get("applied_facets", {}),
            "limit": limit,
            "offset": offset,
            "searchText": str(self.config.get("search_text", "")),
        }
        try:
            data = self.http_client.post_json(
                self._jobs_url(),
                json_body=payload,
                headers=self._workday_headers(),
                retry_429=retry_429,
                bypass_circuit=bypass_circuit,
            )
        except ConnectorError as exc:
            raise self._config_error(exc) from exc
        if not isinstance(data, dict):
            raise ConnectorError("Unexpected Workday list payload type")
        return data

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            data = self._list_page(
                offset=0,
                limit=5,
                retry_429=False,
                bypass_circuit=bypass_circuit,
            )
            postings = data.get("jobPostings") or []
            total = data.get("total", len(postings))
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(postings),
                note=f"Workday returned {len(postings)} sample rows (total {total})",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        # Workday CXS rejects limit > 20 with HTTP 400.
        limit = max(1, min(int(self.config.get("limit", 20)), 20))
        max_pages = int(self.config.get("max_pages", 5))
        results: list[NormalizedJob] = []
        seen_ids: set[str] = set()
        site_base = self._public_site_base()
        fetch_now = datetime.now(UTC)

        for page_idx in range(max_pages):
            offset = page_idx * limit
            data = self._list_page(offset=offset, limit=limit, retry_429=False)
            postings = data.get("jobPostings") or []
            if not postings:
                break

            for row in postings:
                external_path = str(row.get("externalPath") or "").strip()
                bullets = row.get("bulletFields") or []
                ext_id = ""
                if isinstance(bullets, list) and bullets:
                    ext_id = str(bullets[0]).strip()
                if not ext_id and external_path:
                    ext_id = external_path.rstrip("/").split("/")[-1]
                if not ext_id or ext_id in seen_ids:
                    continue
                seen_ids.add(ext_id)

                loc_text = str(row.get("locationsText") or "").strip()
                locs = [loc_text] if loc_text else []
                url = (
                    f"{site_base}{external_path}"
                    if external_path.startswith("/")
                    else f"{site_base}/{external_path}"
                )
                posted = row.get("postedOn")
                posted_raw = str(posted) if posted else None
                results.append(
                    NormalizedJob(
                        external_id=ext_id,
                        title=str(row.get("title") or "").strip(),
                        location_raw=loc_text,
                        locations=locs,
                        url=url,
                        posted_date=posted_raw,
                        posted_at=parse_posted_at(posted_raw, now=fetch_now),
                        workplace_type=normalize_workplace_type(row.get("remoteType")),
                        raw_metadata={"external_path": external_path},
                    )
                )

            if len(postings) < limit:
                break

        return results

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        external_path = str(job.raw_metadata.get("external_path") or "").strip()
        if not external_path:
            raise ConnectorError(f"Workday externalPath missing for {job.external_id}")

        try:
            data = self.http_client.get_json(
                self._detail_url(external_path),
                headers=self._workday_headers(),
                retry_429=False,
            )
        except ConnectorError as exc:
            raise self._config_error(exc) from exc
        if not isinstance(data, dict):
            raise ConnectorError(f"Unexpected Workday detail payload for {job.external_id}")

        info = data.get("jobPostingInfo")
        if not isinstance(info, dict):
            raise ConnectorError(f"Workday jobPostingInfo missing for {job.external_id}")

        resolved_locs: list[str] = []
        primary_loc = info.get("location")
        if isinstance(primary_loc, str) and primary_loc.strip():
            resolved_locs.append(primary_loc.strip())
        for add_loc in info.get("additionalLocations") or []:
            if isinstance(add_loc, str) and add_loc.strip():
                resolved_locs.append(add_loc.strip())

        resolved_locs = dedupe_preserve_order(resolved_locs)
        if resolved_locs:
            job.locations = resolved_locs
            job.location_raw = " | ".join(resolved_locs)

        desc = html_to_text(info.get("jobDescription"))
        if desc:
            job.description_text = desc

        if info.get("externalUrl"):
            job.url = str(info["externalUrl"]).strip()
        if info.get("postedOn") and not job.posted_date:
            posted_raw = str(info["postedOn"])
            job.posted_date = posted_raw
            job.posted_at = parse_posted_at(posted_raw, now=datetime.now(UTC))

        detail_wt = normalize_workplace_type(info.get("remoteType"))
        if detail_wt is not None:
            job.workplace_type = detail_wt

        job.detail_fetched = True
        return job
