"""Base connector abstractions, normalized dataclasses, and HTML utilities."""

from __future__ import annotations

import html
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Any, ClassVar, Literal

if TYPE_CHECKING:
    from datetime import datetime

    from outwall.connectors.http_client import PoliteHttpClient

WorkplaceType = Literal["remote", "hybrid", "onsite"]

_REMOTE_KEYS = frozenset(
    {"remote", "fullyremote", "virtual", "wfh", "workfromhome", "telecommute"}
)
_HYBRID_KEYS = frozenset({"hybrid"})
_ONSITE_KEYS = frozenset({"onsite", "office", "inoffice", "inperson"})


def normalize_workplace_type(raw: object) -> WorkplaceType | None:
    """Map a structured ATS workplace string to a canonical workplace type."""
    if not isinstance(raw, str):
        return None
    key = re.sub(r"[\s_\-]+", "", raw.strip().lower())
    if key in _REMOTE_KEYS:
        return "remote"
    if key in _HYBRID_KEYS:
        return "hybrid"
    if key in _ONSITE_KEYS:
        return "onsite"
    return None


class ConnectorError(Exception):
    """Raised when an ATS portal request fails or returns unexpected data."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class PortalChallengeError(ConnectorError):
    """Raised when an ATS portal responds with a Cloudflare or anti-bot challenge."""


class RateLimitError(ConnectorError):
    """Raised when an ATS portal returns HTTP 429 rate limiting."""


class CircuitOpenError(ConnectorError):
    """Raised when a host cooldown or shared domain circuit breaker is open."""


class UnsupportedConnectorError(ValueError):
    """Raised when a company references an unknown ATS connector type."""


_BLOCK_TAGS = frozenset(
    {
        "p",
        "div",
        "section",
        "article",
        "header",
        "footer",
        "br",
        "hr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "ul",
        "ol",
        "li",
        "tr",
    }
)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        if tag_lower in {"script", "style"}:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag_lower == "li":
            self._parts.append("\n- ")
        elif tag_lower in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower in {"script", "style"} and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag_lower in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        cleaned: list[str] = []
        prev_blank = False
        for line in lines:
            if not line:
                if not prev_blank and cleaned:
                    cleaned.append("")
                prev_blank = True
            else:
                cleaned.append(line)
                prev_blank = False
        return "\n".join(cleaned).strip()


def html_to_text(raw: str | None) -> str:
    """Convert raw or double-escaped HTML into normalized plain text."""
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    if "<" not in unescaped or ">" not in unescaped:
        return re.sub(r"\n{3,}", "\n\n", unescaped).strip()
    parser = _TextExtractor()
    parser.feed(unescaped)
    parser.close()
    return parser.get_text()


def dedupe_preserve_order(items: list[str]) -> list[str]:
    """Deduplicate non-empty strings while preserving insertion order."""
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


@dataclass
class NormalizedJob:
    """Normalized ATS job record emitted by connectors."""

    external_id: str
    title: str
    location_raw: str = ""
    locations: list[str] = field(default_factory=list)
    team: str | None = None
    url: str = ""
    posted_date: str | None = None
    posted_at: datetime | None = None
    description_text: str | None = None
    salary_raw: str | None = None
    workplace_type: WorkplaceType | None = None
    detail_fetched: bool = False
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class HealthCheckResult:
    """Outcome of a live ATS health check for a single company."""

    company_id: str
    ok: bool
    sample_count: int = 0
    note: str = ""
    error: str | None = None


class BaseConnector(ABC):
    """Abstract interface implemented by all public ATS connectors."""

    connector_type: ClassVar[str]
    detail_fetch_max_workers: ClassVar[int | None] = None

    def __init__(
        self,
        company_id: str,
        config: dict[str, Any],
        http_client: PoliteHttpClient,
    ) -> None:
        self.company_id = company_id
        self.config = config
        self.http_client = http_client

    @abstractmethod
    def check(self, *, bypass_circuit: bool = False) -> HealthCheckResult:
        """Verify portal reachability and return sample count."""

    @abstractmethod
    def list_jobs(self) -> list[NormalizedJob]:
        """Fetch summary or full job postings from the ATS portal."""

    @abstractmethod
    def fetch_detail(self, job: NormalizedJob) -> NormalizedJob:
        """Enrich a job posting with full description, locations, and compensation."""
