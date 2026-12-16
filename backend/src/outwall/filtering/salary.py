"""Multi-format annual base salary extraction and parity floor evaluation."""

from __future__ import annotations

import re
from dataclasses import dataclass

_MIN_ANNUAL_SALARY = 60_000
_MAX_ANNUAL_SALARY = 500_000

_HOURLY_OR_NON_SALARY_RE = re.compile(
    r"(?:/\s*(?:hr|hour|mo|month|wk|week|day)|"
    r"\b(?:per\s+hour|hourly|per\s+month|monthly|per\s+day|daily|"
    r"revenue|funding|valuation|market\s+cap|arr|million|billion)\b)",
    re.I,
)

_AMOUNT_CORE = r"(?:\d{2,3}(?:,\d{3})+|\d{5,6}|\d{2,3}(?:\.\d+)?\s*[kK])"
_CURRENCY_PREFIX = r"(?:(?:CA|CAD|C|US|USD)\s*\$|(?:CAD|USD)\s+)"
_OPTIONAL_PREFIX = rf"(?:{_CURRENCY_PREFIX}|\$)"
_DASH_OR_TO = r"(?:\s*[-–—~]\s*|\s+to\s+)"

_BETWEEN_RANGE_RE = re.compile(
    rf"\bbetween\s+(?P<cur1>{_OPTIONAL_PREFIX})\s*(?P<low>{_AMOUNT_CORE})"
    rf"\s+and\s+(?P<cur2>{_OPTIONAL_PREFIX})?\s*(?P<high>{_AMOUNT_CORE})"
    rf"(?:\s*(?P<cur_suf>USD|CAD))?",
    re.I,
)

_PREFIX_RANGE_RE = re.compile(
    rf"(?P<cur1>{_OPTIONAL_PREFIX})\s*(?P<low>{_AMOUNT_CORE})"
    rf"{_DASH_OR_TO}"
    rf"(?P<cur2>{_OPTIONAL_PREFIX})?\s*(?P<high>{_AMOUNT_CORE})"
    rf"(?:\s*(?P<cur_suf>USD|CAD))?",
    re.I,
)

_SUFFIX_RANGE_RE = re.compile(
    rf"(?P<low>{_AMOUNT_CORE})\s*(?P<cur1>USD|CAD)?{_DASH_OR_TO}"
    rf"(?P<high>{_AMOUNT_CORE})\s*(?P<cur2>USD|CAD)\b",
    re.I,
)

_SINGLE_ANNUAL_RE = re.compile(
    rf"(?:base\s+(?:salary|pay)|annual(?:ly)?\s+(?:salary|pay|base)?)\D{{0,24}}"
    rf"(?P<cur>{_OPTIONAL_PREFIX})?\s*(?P<val>{_AMOUNT_CORE})\s*(?P<cur_suf>USD|CAD)?",
    re.I,
)


@dataclass
class SalaryExtraction:
    """Extracted annual base salary range and metadata."""

    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_raw: str | None = None


def _parse_amount(token: str) -> int | None:
    cleaned = token.strip().replace(",", "")
    multiplier = 1
    if cleaned.lower().endswith("k"):
        cleaned = cleaned[:-1].strip()
        multiplier = 1000
    try:
        value = int(round(float(cleaned) * multiplier))
    except ValueError:
        return None
    if not (_MIN_ANNUAL_SALARY <= value <= _MAX_ANNUAL_SALARY):
        return None
    return value


def _infer_currency(*tokens: str | None, default_currency: str = "USD") -> str:
    joined = " ".join(t for t in tokens if t).upper()
    if "CAD" in joined or "CA$" in joined or "C$" in joined:
        return "CAD"
    if "USD" in joined or "US$" in joined:
        return "USD"
    return default_currency.upper()


def _has_disqualifying_context(text: str, start: int, end: int) -> bool:
    before = text[max(0, start - 25) : start]
    after = text[end : min(len(text), end + 35)]
    inside = text[start:end]
    if _HOURLY_OR_NON_SALARY_RE.search(inside) or _HOURLY_OR_NON_SALARY_RE.search(after):
        return True
    if re.search(r"(?:revenue|funding|valuation)\s*(?:of|:)?\s*$", before, re.I):
        return True
    if re.match(r"^\s*,\d{3}\b", after):
        # Match stopped mid-number (e.g., $400,000,000 where first 6 digits matched)
        return True
    return False


def extract_salary(text: str | None, default_currency: str = "USD") -> SalaryExtraction:
    """Extract annual base salary range from text across US/CA formatting styles."""
    if not text or not text.strip():
        return SalaryExtraction()

    candidates: list[tuple[int, int, str, str]] = []

    for pattern in (_BETWEEN_RANGE_RE, _PREFIX_RANGE_RE, _SUFFIX_RANGE_RE):
        for match in pattern.finditer(text):
            if _has_disqualifying_context(text, match.start(), match.end()):
                continue
            low = _parse_amount(match.group("low"))
            high = _parse_amount(match.group("high"))
            if low is None or high is None or low > high:
                continue
            gd = match.groupdict()
            currency = _infer_currency(
                gd.get("cur1"),
                gd.get("cur2"),
                gd.get("cur_suf"),
                default_currency=default_currency,
            )
            candidates.append((low, high, currency, match.group(0).strip()))

    if candidates:
        best = max(candidates, key=lambda c: (c[1], c[0]))
        return SalaryExtraction(
            salary_min=best[0],
            salary_max=best[1],
            salary_currency=best[2],
            salary_raw=best[3][:255],
        )

    for match in _SINGLE_ANNUAL_RE.finditer(text):
        if _has_disqualifying_context(text, match.start(), match.end()):
            continue
        val = _parse_amount(match.group("val"))
        if val is None:
            continue
        gd = match.groupdict()
        currency = _infer_currency(
            gd.get("cur"), gd.get("cur_suf"), default_currency=default_currency
        )
        return SalaryExtraction(
            salary_min=val,
            salary_max=val,
            salary_currency=currency,
            salary_raw=match.group(0).strip()[:255],
        )

    return SalaryExtraction()


def _convert_currency(
    amount: int, from_currency: str, to_currency: str, usd_to_cad: float
) -> float:
    src = from_currency.upper()
    dst = to_currency.upper()
    if src == dst:
        return float(amount)
    if src == "CAD" and dst == "USD":
        return float(amount) / usd_to_cad
    if src == "USD" and dst == "CAD":
        return float(amount) * usd_to_cad
    return float(amount)


def evaluate_salary_floor(
    salary_min: int | None,
    salary_max: int | None,
    salary_currency: str | None,
    floor_amount: int,
    floor_currency: str,
    usd_to_cad: float = 1.38,
) -> str:
    """Evaluate extracted salary against a territory's regional parity floor."""
    if salary_min is None and salary_max is None:
        return "unlisted"

    effective_low = salary_min if salary_min is not None else salary_max
    effective_high = salary_max if salary_max is not None else salary_min
    assert effective_low is not None and effective_high is not None

    src_currency = (salary_currency or floor_currency).upper()
    conv_low = _convert_currency(effective_low, src_currency, floor_currency, usd_to_cad)
    conv_high = _convert_currency(effective_high, src_currency, floor_currency, usd_to_cad)

    if conv_high < floor_amount:
        return "below_floor"
    if conv_low >= floor_amount:
        return "meets_floor"
    return "straddles_floor"
