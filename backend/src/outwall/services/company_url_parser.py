"""Deterministic offline parser for public ATS career portal URLs."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

_SUPPORTED_EXAMPLES = (
    "Greenhouse (boards.greenhouse.io/<token>, job-boards.greenhouse.io/<token>), "
    "Lever (jobs.lever.co/<site>), "
    "Ashby (jobs.ashbyhq.com/<job_board_name>), "
    "SmartRecruiters (jobs.smartrecruiters.com/<company_identifier>, "
    "careers.smartrecruiters.com/<company_identifier>), "
    "Rippling (ats.rippling.com/<slug>), "
    "UKG Pro (https://<host>.ultipro.com/<tenant>/JobBoard/<board_id>), "
    "Workday (https://<tenant>.<wd_instance>.myworkdayjobs.com/[<locale>/]<site> "
    "or https://<wd_instance>.myworkdaysite.com/[<locale>/]recruiting/<tenant>/<site>), "
    "Oracle Recruiting Cloud (https://<host>.oraclecloud.com/.../sites/<site_number>/...), "
    "Google Careers (careers.google.com or google.com/about/careers), "
    "Apple (jobs.apple.com), or Amazon (amazon.jobs)"
)

_SCHEME_PREFIX_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_CAMEL_BOUNDARY_1 = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_CAMEL_BOUNDARY_2 = re.compile(r"(?<=[A-Z])(?=[A-Z][a-z])")
_ID_INVALID_RE = re.compile(r"[^a-z0-9_-]+")
_ID_DASHES_RE = re.compile(r"-{2,}")
_ID_VALID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

_WORKDAY_HOST_RE = re.compile(
    r"^(?P<host_label>[a-z0-9-]+)\.(?P<wd_instance>wd\d+)\.myworkdayjobs\.com$"
)
_WORKDAY_SITE_HOST_RE = re.compile(
    r"^(?P<wd_instance>wd\d+)\.myworkdaysite\.com$"
)
_WORKDAY_LOCALE_RE = re.compile(r"^[a-z]{2}(?:-[a-zA-Z]{2})?$")
_APPLE_LOCALE_RE = re.compile(r"^[a-z]{2}-[a-z]{2}$")

_GREENHOUSE_HOSTS = frozenset({"boards.greenhouse.io", "job-boards.greenhouse.io"})
_SMARTRECRUITERS_HOSTS = frozenset(
    {"jobs.smartrecruiters.com", "careers.smartrecruiters.com"}
)
_APPLE_HOSTS = frozenset({"jobs.apple.com", "www.jobs.apple.com"})
_AMAZON_HOSTS = frozenset({"amazon.jobs", "www.amazon.jobs"})
_GOOGLE_CAREERS_HOSTS = frozenset({"careers.google.com", "www.careers.google.com"})
_GOOGLE_MAIN_HOSTS = frozenset({"google.com", "www.google.com"})


@dataclass(frozen=True, slots=True)
class ParsedCompanyDraft:
    """Pre-filled company draft extracted from a supported career portal URL."""

    id: str
    name: str
    connector_type: str
    connector_config_json: dict[str, Any]
    broad_portal: bool = False


def humanize_company_name(raw: str) -> str:
    """Derive a clean human-readable display name from a portal token or slug."""
    spaced = _CAMEL_BOUNDARY_1.sub(" ", raw.strip())
    spaced = _CAMEL_BOUNDARY_2.sub(" ", spaced)
    spaced = re.sub(r"[_-]+", " ", spaced)
    words = [word for word in spaced.split() if word]
    if not words:
        raise ValueError("Unable to derive company name from URL.")

    formatted: list[str] = []
    for word in words:
        if len(word) <= 4 and word.isupper():
            formatted.append(word)
        else:
            formatted.append(word[:1].upper() + word[1:].lower())
    return " ".join(formatted)


def slugify_company_id(raw: str) -> str:
    """Derive a valid lowercase company ID slug matching `^[a-z0-9][a-z0-9_-]*$`."""
    split = _CAMEL_BOUNDARY_1.sub("-", raw.strip())
    split = _CAMEL_BOUNDARY_2.sub("-", split)
    lowered = split.lower()
    cleaned = _ID_INVALID_RE.sub("-", lowered)
    cleaned = _ID_DASHES_RE.sub("-", cleaned).strip("-_")
    if len(cleaned) > 128:
        cleaned = cleaned[:128].strip("-_")
    if not cleaned or not _ID_VALID_RE.match(cleaned):
        raise ValueError("Unable to derive a valid company id slug from URL.")
    return cleaned


def _normalize_url(raw_url: str):
    candidate = raw_url.strip()
    if not candidate:
        raise ValueError("Career URL cannot be empty.")

    if "://" in candidate:
        parsed = urlparse(candidate)
        if parsed.scheme.lower() not in {"http", "https"}:
            raise ValueError(
                f"Unsupported URL scheme '{parsed.scheme}'. Use an https:// or http:// URL."
            )
    else:
        if _SCHEME_PREFIX_RE.match(candidate):
            raise ValueError("Unsupported URL scheme. Use an https:// or http:// URL.")
        parsed = urlparse(f"https://{candidate}")

    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError(
            f"Invalid career URL '{raw_url}'. Supported formats: {_SUPPORTED_EXAMPLES}."
        )
    return parsed, host


def parse_company_career_url(raw_url: str) -> ParsedCompanyDraft:
    """Deterministically parse a supported public ATS URL into a company draft."""
    parsed, host = _normalize_url(raw_url)
    segments = [unquote(seg).strip() for seg in parsed.path.split("/") if seg.strip()]
    query_params = parse_qs(parsed.query)

    if host in _GREENHOUSE_HOSTS:
        token = ""
        if segments and segments[0].lower() == "embed":
            token = (query_params.get("for") or [""])[0].strip()
        elif segments:
            token = segments[0]
        if not token or token.lower() in {"embed", "jobs"}:
            raise ValueError(
                "Greenhouse URL must include a board token, e.g. "
                "https://boards.greenhouse.io/<board_token>."
            )
        return ParsedCompanyDraft(
            id=slugify_company_id(token),
            name=humanize_company_name(token),
            connector_type="greenhouse",
            connector_config_json={"board_token": token},
            broad_portal=False,
        )

    if host == "jobs.lever.co":
        if not segments:
            raise ValueError(
                "Lever URL must include a company site slug, e.g. https://jobs.lever.co/<site>."
            )
        site = segments[0]
        return ParsedCompanyDraft(
            id=slugify_company_id(site),
            name=humanize_company_name(site),
            connector_type="lever",
            connector_config_json={"site": site},
            broad_portal=False,
        )

    if host == "jobs.ashbyhq.com":
        if not segments:
            raise ValueError(
                "Ashby URL must include a job board name, e.g. "
                "https://jobs.ashbyhq.com/<job_board_name>."
            )
        board_name = segments[0]
        return ParsedCompanyDraft(
            id=slugify_company_id(board_name),
            name=humanize_company_name(board_name),
            connector_type="ashby",
            connector_config_json={"job_board_name": board_name},
            broad_portal=False,
        )

    if host in _SMARTRECRUITERS_HOSTS:
        if not segments:
            raise ValueError(
                "SmartRecruiters URL must include a company identifier, e.g. "
                "https://jobs.smartrecruiters.com/<company_identifier>."
            )
        company_identifier = segments[0]
        return ParsedCompanyDraft(
            id=slugify_company_id(company_identifier),
            name=humanize_company_name(company_identifier),
            connector_type="smartrecruiters",
            connector_config_json={"company_identifier": company_identifier},
            broad_portal=False,
        )

    wd_match = _WORKDAY_HOST_RE.fullmatch(host)
    if wd_match:
        # Workday tenant IDs never contain hyphens; DNS host labels never contain
        # underscores, so hyphenated host labels map to underscore tenant IDs.
        tenant = wd_match.group("host_label").replace("-", "_")
        wd_instance = wd_match.group("wd_instance")
        if not segments:
            raise ValueError(
                "Workday URL must include a career site path, e.g. "
                f"https://{host}/en-US/<site>."
            )
        if _WORKDAY_LOCALE_RE.fullmatch(segments[0]):
            if len(segments) < 2:
                raise ValueError(
                    "Workday URL is missing the career site segment after the locale, e.g. "
                    f"https://{host}/{segments[0]}/<site>."
                )
            site = segments[1]
        else:
            site = segments[0]

        return ParsedCompanyDraft(
            id=slugify_company_id(tenant),
            name=humanize_company_name(tenant),
            connector_type="workday",
            connector_config_json={
                "tenant": tenant,
                "wd_instance": wd_instance,
                "site": site,
                "search_text": "",
                "limit": 20,
                "max_pages": 5,
            },
            broad_portal=False,
        )

    site_host_match = _WORKDAY_SITE_HOST_RE.fullmatch(host)
    if site_host_match:
        wd_instance = site_host_match.group("wd_instance")
        idx = 1 if segments and _WORKDAY_LOCALE_RE.fullmatch(segments[0]) else 0
        if len(segments) < idx + 3 or segments[idx].lower() != "recruiting":
            raise ValueError(
                "Workday myworkdaysite URL must use the path "
                "[<locale>/]recruiting/<tenant>/<site>, e.g. "
                f"https://{host}/recruiting/<tenant>/<site>."
            )
        tenant = segments[idx + 1]
        site = segments[idx + 2]
        return ParsedCompanyDraft(
            id=slugify_company_id(tenant),
            name=humanize_company_name(tenant),
            connector_type="workday",
            connector_config_json={
                "tenant": tenant,
                "wd_instance": wd_instance,
                "site": site,
                "host": host,
                "search_text": "",
                "limit": 20,
                "max_pages": 5,
            },
            broad_portal=False,
        )

    if host in _APPLE_HOSTS:
        locale = "en-us"
        if segments and _APPLE_LOCALE_RE.fullmatch(segments[0].lower()):
            locale = segments[0].lower()
        search_terms = [
            term.strip() for term in query_params.get("search", []) if term.strip()
        ]
        queries = search_terms if search_terms else ["systems"]
        return ParsedCompanyDraft(
            id="apple",
            name="Apple",
            connector_type="apple",
            connector_config_json={
                "locale": locale,
                "queries": queries,
                "max_pages": 3,
            },
            broad_portal=True,
        )

    if host in _AMAZON_HOSTS:
        base_query = (query_params.get("base_query") or [""])[0].strip()
        return ParsedCompanyDraft(
            id="amazon",
            name="Amazon",
            connector_type="amazon",
            connector_config_json={
                "query": base_query,
                "max_pages": 3,
                "result_limit": 100,
            },
            broad_portal=True,
        )

    if host == "ats.rippling.com":
        if not segments:
            raise ValueError(
                "Rippling URL must include a board slug, e.g. "
                "https://ats.rippling.com/<slug>."
            )
        slug = segments[0]
        return ParsedCompanyDraft(
            id=slugify_company_id(slug),
            name=humanize_company_name(slug),
            connector_type="rippling",
            connector_config_json={"slug": slug},
            broad_portal=False,
        )

    if host.endswith(".ultipro.com") or host.endswith(".ultipro.ca"):
        if len(segments) < 3 or segments[1].lower() != "jobboard":
            raise ValueError(
                "UKG Pro Recruiting URL must use the path /<tenant>/JobBoard/<board_id>, "
                f"e.g. https://{host}/<tenant>/JobBoard/<board_id>."
            )
        tenant = segments[0]
        board_id = segments[2]
        return ParsedCompanyDraft(
            id=slugify_company_id(tenant),
            name=humanize_company_name(tenant),
            connector_type="ukg_pro",
            connector_config_json={
                "host": host,
                "tenant": tenant,
                "board_id": board_id,
                "search_text": "",
                "limit": 50,
                "max_pages": 5,
            },
            broad_portal=False,
        )

    if host in _GOOGLE_CAREERS_HOSTS or (
        host in _GOOGLE_MAIN_HOSTS
        and len(segments) >= 2
        and segments[0].lower() == "about"
        and segments[1].lower() == "careers"
    ):
        return ParsedCompanyDraft(
            id="google",
            name="Google",
            connector_type="google_careers",
            connector_config_json={
                "query": "",
                "employer": "",
                "max_jobs": 500,
            },
            broad_portal=True,
        )

    if host.endswith(".oraclecloud.com"):
        site_number = ""
        for idx, segment in enumerate(segments):
            if segment.lower() == "sites" and idx + 1 < len(segments):
                site_number = segments[idx + 1]
                break
        if not site_number:
            raise ValueError(
                "Oracle Recruiting Cloud URL must include a /sites/<site_number> path "
                f"segment, e.g. https://{host}/hcmUI/CandidateExperience/en/sites/CX_1/requisitions."
            )
        host_label = host.split(".")[0]
        trimmed_label = host_label[3:] if host_label.startswith("fa-") else host_label
        id_label = trimmed_label or host_label
        return ParsedCompanyDraft(
            id=slugify_company_id(id_label),
            name=humanize_company_name(id_label),
            connector_type="oracle_recruiting",
            connector_config_json={
                "host": host,
                "site_number": site_number,
                "search_text": "",
                "limit": 100,
                "max_pages": 5,
            },
            broad_portal=False,
        )

    raise ValueError(
        f"Unsupported career URL host '{host}'. Supported ATS formats: {_SUPPORTED_EXAMPLES}."
    )
