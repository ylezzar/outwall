"""Google Careers public XML feed streaming connector."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Iterator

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

DEFAULT_GOOGLE_FEED_URL = "https://www.google.com/about/careers/applications/jobs/feed.xml"
_CHECK_SAMPLE_LIMIT = 5


class _ChunkStreamReader:
    """File-like adapter around a byte-chunk iterator for ElementTree.iterparse."""

    def __init__(self, chunks: Iterator[bytes]) -> None:
        self._chunks = iter(chunks)
        self._buffer = bytearray()
        self._eof = False

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            while not self._eof:
                try:
                    self._buffer.extend(next(self._chunks))
                except StopIteration:
                    self._eof = True
            data = bytes(self._buffer)
            self._buffer.clear()
            return data

        while len(self._buffer) < size and not self._eof:
            try:
                self._buffer.extend(next(self._chunks))
            except StopIteration:
                self._eof = True
        if not self._buffer:
            return b""
        data = bytes(self._buffer[:size])
        del self._buffer[:size]
        return data


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _child_text(elem: ET.Element, name: str) -> str:
    for child in elem:
        if _local_tag(child.tag) == name:
            return (child.text or "").strip()
    return ""


def _parse_locations(elem: ET.Element) -> list[str]:
    entries: list[str] = []
    for child in elem:
        if _local_tag(child.tag) != "locations":
            continue
        for loc in child:
            if _local_tag(loc.tag) != "location":
                continue
            parts = [
                _child_text(loc, key)
                for key in ("city", "state", "country")
                if _child_text(loc, key)
            ]
            if parts:
                entries.append(", ".join(parts))
    return dedupe_preserve_order(entries)


def _parse_categories(elem: ET.Element) -> list[str]:
    cats: list[str] = []
    for child in elem:
        if _local_tag(child.tag) != "categories":
            continue
        for cat in child:
            if _local_tag(cat.tag) == "category":
                text = (cat.text or "").strip()
                if text:
                    cats.append(text)
    return dedupe_preserve_order(cats)


def _parse_workplace(elem: ET.Element) -> WorkplaceType | None:
    wt = normalize_workplace_type(_child_text(elem, "remote"))
    if wt is not None:
        return wt
    if _child_text(elem, "isHybrid").lower() == "yes":
        return "hybrid"
    if _child_text(elem, "isRemote").lower() == "yes":
        return "remote"
    return None


def _parse_job_element(elem: ET.Element) -> NormalizedJob | None:
    job_id = _child_text(elem, "jobid")
    if not job_id:
        return None
    title = _child_text(elem, "title")
    description = html_to_text(_child_text(elem, "description")) or None
    url = _child_text(elem, "url")
    published = _child_text(elem, "published") or None
    employer = _child_text(elem, "employer")
    categories = _parse_categories(elem)
    team_parts = [part for part in (employer, ", ".join(categories)) if part]
    team = " | ".join(team_parts) or None
    locs = _parse_locations(elem)
    return NormalizedJob(
        external_id=job_id,
        title=title,
        location_raw=" | ".join(locs),
        locations=locs,
        team=team,
        url=url,
        posted_date=published,
        posted_at=parse_posted_at(published),
        description_text=description,
        workplace_type=_parse_workplace(elem),
        detail_fetched=True,
        raw_metadata={"employer": employer, "categories": categories},
    )


class GoogleCareersConnector(BaseConnector):
    """Streaming XML feed connector for Google Careers."""

    connector_type = "google_careers"

    def _feed_url(self) -> str:
        raw = str(self.config.get("feed_url") or "").strip()
        return raw or DEFAULT_GOOGLE_FEED_URL

    def _max_jobs(self) -> int:
        try:
            value = int(self.config.get("max_jobs", 500))
        except (TypeError, ValueError):
            value = 500
        return max(1, value)

    def _query(self) -> str:
        return str(self.config.get("query", "")).strip().lower()

    def _employer(self) -> str:
        return str(self.config.get("employer", "")).strip().lower()

    def _matches_filters(
        self, job: NormalizedJob, *, query: str, employer_filter: str
    ) -> bool:
        job_employer = str(job.raw_metadata.get("employer") or "").lower()
        if employer_filter and employer_filter not in job_employer:
            return False
        if not query:
            return True
        categories = " ".join(job.raw_metadata.get("categories") or []).lower()
        haystack = " ".join(
            (
                job.title.lower(),
                (job.description_text or "").lower(),
                job_employer,
                categories,
            )
        )
        return query in haystack

    def _stream_jobs(
        self,
        *,
        limit: int,
        query: str = "",
        employer_filter: str = "",
        bypass_circuit: bool = False,
    ) -> list[NormalizedJob]:
        feed_url = self._feed_url()
        results: list[NormalizedJob] = []
        seen_ids: set[str] = set()
        saw_root = False
        headers = {"Accept": "application/xml, text/xml", "Accept-Encoding": "gzip"}

        with self.http_client.stream_bytes(
            feed_url,
            headers=headers,
            bypass_circuit=bypass_circuit,
        ) as chunks:
            reader = _ChunkStreamReader(chunks)
            try:
                for _event, elem in ET.iterparse(reader, events=("end",)):
                    tag = _local_tag(elem.tag)
                    if tag == "jobs":
                        saw_root = True
                        elem.clear()
                        continue
                    if tag != "job":
                        continue

                    saw_root = True
                    job = _parse_job_element(elem)
                    elem.clear()
                    if job is None or job.external_id in seen_ids:
                        continue
                    if not self._matches_filters(
                        job, query=query, employer_filter=employer_filter
                    ):
                        continue
                    seen_ids.add(job.external_id)
                    results.append(job)
                    if len(results) >= limit:
                        return results
            except ET.ParseError as exc:
                raise ConnectorError(
                    f"Malformed XML in Google Careers feed '{feed_url}': {exc}"
                ) from exc

        if not saw_root:
            raise ConnectorError(
                f"Google Careers feed '{feed_url}' did not contain a valid <jobs> XML root."
            )
        return results

    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        try:
            sample = self._stream_jobs(
                limit=_CHECK_SAMPLE_LIMIT,
                bypass_circuit=bypass_circuit,
            )
            return HealthCheckResult(
                company_id=self.company_id,
                ok=True,
                sample_count=len(sample),
                note=f"Google Careers XML feed returned {len(sample)} sample jobs",
            )
        except Exception as exc:
            return HealthCheckResult(
                company_id=self.company_id,
                ok=False,
                error=str(exc),
            )

    def list_jobs(self) -> list[NormalizedJob]:
        return self._stream_jobs(
            limit=self._max_jobs(),
            query=self._query(),
            employer_filter=self._employer(),
        )

    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        job.detail_fetched = True
        return job
