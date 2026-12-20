"""Target territory matching and city/region disambiguation."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from outwall.models import Territory

_PLACEHOLDER_RE = re.compile(r"^\s*(?:\d+\s+locations?|multiple\s+locations?)\s*$", re.I)
_REMOTE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?:remote|virtual|work\s+from\s+home|wfh|home\s+office|telecommute|telework|distributed)"
    r"(?![A-Za-z0-9])",
    re.I,
)
_NON_REMOTE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:hybrid|on[\s-]?site|in[\s-]?office|in[\s-]?person)(?![A-Za-z0-9])",
    re.I,
)
_STANDALONE_REMOTE_RE = re.compile(
    r"^\s*(?:remote|virtual|work\s+from\s+home|wfh|telecommute|telework)(?:\s+only)?\s*$",
    re.I,
)
# Case-sensitive ISO-3 country code so English "can" never matches.
_ISO3_CAN_RE = re.compile(r"(?<![A-Za-z0-9])CAN(?![A-Za-z0-9])")


@dataclass
class TerritoryMatchResult:
    """Outcome of matching job locations against prioritized user territories."""

    matched_territory: Territory | None = None
    matched_territories: list[Territory] = field(default_factory=list)
    is_placeholder: bool = False


def _split_locations(locations: Sequence[str], location_raw: str) -> list[str]:
    raw_items = list(locations) if locations else ([location_raw] if location_raw else [])
    tokens: list[str] = []
    for entry in raw_items:
        for part in re.split(r"[|;]", entry):
            cleaned = part.strip()
            if cleaned:
                tokens.append(cleaned)
    return tokens


def is_placeholder_location(locations: Sequence[str], location_raw: str) -> bool:
    """Return True if locations only contain placeholders like '3 Locations'."""
    tokens = _split_locations(locations, location_raw)
    if not tokens:
        return False
    return all(bool(_PLACEHOLDER_RE.match(tok)) for tok in tokens)


def _word_pattern(phrase: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(phrase)}(?![A-Za-z0-9])", re.I)


def _matches_territory_token(location_str: str, territory: Territory) -> bool:
    for excl in territory.exclude_patterns_json or []:
        if excl and _word_pattern(excl).search(location_str):
            return False

    ambiguous = territory.ambiguous_city_json or {}
    city = str(ambiguous.get("city") or "").strip()
    if city and _word_pattern(city).search(location_str):
        for excl_token in ambiguous.get("exclude_any") or []:
            if excl_token and _word_pattern(str(excl_token)).search(location_str):
                return False
        req_tokens = [str(tok) for tok in (ambiguous.get("require_any") or []) if tok]
        if req_tokens and not any(
            _word_pattern(tok).search(location_str) for tok in req_tokens
        ):
            return False

    for pat in territory.patterns_json or []:
        if pat and _word_pattern(pat).search(location_str):
            return True

    state_abbrev = (territory.state_abbrev or "").strip()
    if state_abbrev:
        state_re = re.compile(
            rf"(?:,\s*|-\s*){re.escape(state_abbrev)}(?:\s*,|\s*$|\s+\d|\s*\))",
            re.I,
        )
        if state_re.search(location_str):
            return True

    return False


def _matches_geo(location_str: str, territory: Territory) -> bool:
    if _matches_territory_token(location_str, territory):
        return True
    if (territory.country or "").upper() == "CA" and _ISO3_CAN_RE.search(location_str):
        return not any(
            excl and _word_pattern(excl).search(location_str)
            for excl in territory.exclude_patterns_json or []
        )
    return False


def _matches_remote_only(
    tokens: Sequence[str], territory: Territory, workplace_type: str | None
) -> bool:
    """Require a single token to satisfy geography plus remote eligibility."""
    job_non_remote = workplace_type in {"hybrid", "onsite"}
    standalone = any(_STANDALONE_REMOTE_RE.match(tok) for tok in tokens)
    job_remote = not job_non_remote and (workplace_type == "remote" or standalone)
    for tok in tokens:
        if _NON_REMOTE_TOKEN_RE.search(tok) or _STANDALONE_REMOTE_RE.match(tok):
            continue
        if not _matches_geo(tok, territory):
            continue
        if _REMOTE_TOKEN_RE.search(tok) or job_remote:
            return True
    return False


def match_territories(
    locations: Sequence[str],
    location_raw: str,
    territories: Sequence[Territory],
    workplace_type: str | None = None,
) -> TerritoryMatchResult:
    """Match job locations against user territories ordered by priority."""
    tokens = _split_locations(locations, location_raw)
    if not tokens:
        return TerritoryMatchResult(is_placeholder=False)

    if all(_PLACEHOLDER_RE.match(tok) for tok in tokens):
        return TerritoryMatchResult(is_placeholder=True)

    ordered = sorted(territories, key=lambda t: (t.priority, t.slug))
    matched: list[Territory] = []
    for territory in ordered:
        if getattr(territory, "remote_only", False):
            if _matches_remote_only(tokens, territory, workplace_type):
                matched.append(territory)
        elif any(_matches_territory_token(tok, territory) for tok in tokens):
            matched.append(territory)

    return TerritoryMatchResult(
        matched_territory=matched[0] if matched else None,
        matched_territories=matched,
        is_placeholder=False,
    )
