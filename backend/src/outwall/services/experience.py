"""Pure-Python experience-interval calculation, half-up rounding, and degree ranking."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from outwall.schemas import EducationEntry, ExperienceHighlight

_MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

_RANGE_SPLIT_RE = re.compile(r"\s*(?:[-–—]|\bto\b)\s*", re.I)
_PRESENT_RE = re.compile(r"^(?:present|current|now|ongoing)$", re.I)
_MONTH_YEAR_RE = re.compile(r"^([a-zA-Z]+)\.?\s+(\d{4})$")
_YEAR_MONTH_RE = re.compile(r"^(\d{4})[-/](\d{1,2})$")
_BARE_YEAR_RE = re.compile(r"^(\d{4})$")

_PHD_RE = re.compile(r"\b(?:ph\.?\s*d\.?|doctorate|doctoral|d\.?\s*phil\.?)\b", re.I)
_MASTERS_RE = re.compile(
    r"\b(?:m\.?\s*a\.?\s*sc\.?|m\.?\s*sc\.?|m\.?\s*s\.?|m\.?\s*eng\.?|m\.?\s*a\.?|master'?s?|mba)\b",
    re.I,
)
_BACHELORS_RE = re.compile(
    r"\b(?:b\.?\s*a\.?\s*sc\.?|b\.?\s*sc\.?|b\.?\s*s\.?|b\.?\s*eng\.?|b\.?\s*a\.?|bachelor'?s?)\b",
    re.I,
)


def round_yoe_half_up(years: float) -> int:
    """Round years of experience to the nearest integer using standard half-up rounding."""
    return int(Decimal(str(years)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _parse_endpoint(token: str, *, reference_date: date) -> int | None:
    cleaned = token.strip()
    if not cleaned:
        return None
    if _PRESENT_RE.match(cleaned):
        return reference_date.year * 12 + (reference_date.month - 1)

    m_my = _MONTH_YEAR_RE.match(cleaned)
    if m_my:
        month = _MONTH_MAP.get(m_my.group(1).lower())
        if month is None:
            return None
        year = int(m_my.group(2))
        if not (1950 <= year <= 2100):
            return None
        return year * 12 + (month - 1)

    m_ym = _YEAR_MONTH_RE.match(cleaned)
    if m_ym:
        year = int(m_ym.group(1))
        month = int(m_ym.group(2))
        if not (1950 <= year <= 2100 and 1 <= month <= 12):
            return None
        return year * 12 + (month - 1)

    m_y = _BARE_YEAR_RE.match(cleaned)
    if m_y:
        year = int(m_y.group(1))
        if not (1950 <= year <= 2100):
            return None
        return year * 12

    return None


def parse_period_interval(
    period: str | None,
    *,
    reference_date: date | None = None,
) -> tuple[int, int] | None:
    """Parse a free-text period string into a half-open [start_ym, end_ym) month interval."""
    if not period:
        return None
    cleaned = period.strip()
    if not cleaned:
        return None

    ref = reference_date or datetime.now(UTC).date()
    # Handle YYYY-MM - YYYY-MM before generic hyphen split
    ym_range = re.match(
        r"^\s*(\d{4}[-/]\d{1,2})\s*(?:[-–—]|\bto\b)\s*(\d{4}[-/]\d{1,2}|present|current|now|ongoing)\s*$",
        cleaned,
        re.I,
    )
    if ym_range:
        parts = [ym_range.group(1), ym_range.group(2)]
    else:
        parts = _RANGE_SPLIT_RE.split(cleaned)
    if len(parts) != 2:
        return None

    start_ym = _parse_endpoint(parts[0], reference_date=ref)
    end_ym = _parse_endpoint(parts[1], reference_date=ref)
    if start_ym is None or end_ym is None or end_ym <= start_ym:
        return None
    return start_ym, end_ym


def compute_merged_experience_months(
    experience_highlights: Sequence[ExperienceHighlight | Mapping[str, Any]] | None,
    *,
    reference_date: date | None = None,
) -> int:
    """Merge overlapping/adjacent period intervals and return total non-overlapping months."""
    if not experience_highlights:
        return 0

    ref = reference_date or datetime.now(UTC).date()
    intervals: list[tuple[int, int]] = []
    for entry in experience_highlights:
        if isinstance(entry, ExperienceHighlight):
            period = entry.period
        elif isinstance(entry, Mapping):
            raw = entry.get("period")
            period = str(raw) if raw is not None else None
        else:
            continue
        parsed = parse_period_interval(period, reference_date=ref)
        if parsed is not None:
            intervals.append(parsed)

    if not intervals:
        return 0

    intervals.sort()
    merged_start, merged_end = intervals[0]
    total_months = 0
    for start_ym, end_ym in intervals[1:]:
        if start_ym <= merged_end:
            if end_ym > merged_end:
                merged_end = end_ym
        else:
            total_months += merged_end - merged_start
            merged_start, merged_end = start_ym, end_ym
    total_months += merged_end - merged_start
    return total_months


def compute_effective_yoe(
    years_of_experience: float | None,
    experience_highlights: Sequence[ExperienceHighlight | Mapping[str, Any]] | None,
    *,
    reference_date: date | None = None,
) -> int | None:
    """Compute effective integer YoE using half-up rounding from override or merged periods."""
    if years_of_experience is not None:
        return round_yoe_half_up(years_of_experience)

    total_months = compute_merged_experience_months(
        experience_highlights,
        reference_date=reference_date,
    )
    if total_months <= 0:
        return None
    return (total_months + 6) // 12


def highest_degree_rank(
    education: Sequence[EducationEntry | Mapping[str, Any]] | None,
) -> int:
    """Return candidate highest degree rank: 0=none, 1=bachelor, 2=master, 3=phd."""
    if not education:
        return 0
    best = 0
    for entry in education:
        if isinstance(entry, EducationEntry):
            degree = entry.degree
        elif isinstance(entry, Mapping):
            degree = str(entry.get("degree") or "")
        else:
            continue
        if _PHD_RE.search(degree):
            return 3
        if _MASTERS_RE.search(degree):
            best = max(best, 2)
        elif _BACHELORS_RE.search(degree):
            best = max(best, 1)
    return best
