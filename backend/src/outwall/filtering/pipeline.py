"""Orchestrated Stage-2 deterministic filtering pipeline."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from outwall.filtering.keywords import check_title_exclusion, score_keywords
from outwall.filtering.salary import SalaryExtraction, evaluate_salary_floor, extract_salary
from outwall.filtering.territory import TerritoryMatchResult, match_territories
from outwall.models import Territory
from outwall.seed import load_defaults_config


@dataclass
class FilterConfig:
    """Configuration driving Stage-2 title, keyword, and broad-portal filters."""

    excluded_title_keywords: list[str] = field(default_factory=list)
    excluded_team_keywords: list[str] = field(default_factory=list)
    positive_keywords: dict[str, int] = field(default_factory=dict)
    broad_portal_min_pre_score: int = 3


def filter_config_from_defaults(seed_path: Path | None = None) -> FilterConfig:
    """Build a FilterConfig from defaults.json."""
    data = load_defaults_config(seed_path)
    fc: dict[str, Any] = data.get("filter_config", {})
    return FilterConfig(
        excluded_title_keywords=list(fc.get("excluded_title_keywords", [])),
        excluded_team_keywords=list(fc.get("excluded_team_keywords", [])),
        positive_keywords={
            str(k): int(v) for k, v in (fc.get("positive_keywords") or {}).items()
        },
        broad_portal_min_pre_score=int(fc.get("broad_portal_min_pre_score", 3)),
    )


@dataclass
class PreDetailResult:
    """Pre-detail Stage-2 check outcome (allows deferring Workday placeholders)."""

    passed: bool
    triage_status: str | None = None
    filter_reason: str | None = None
    deferred_placeholder: bool = False
    territory_match: TerritoryMatchResult = field(default_factory=TerritoryMatchResult)


@dataclass
class Stage2Result:
    """Full Stage-2 deterministic filtering verdict."""

    triage_status: str
    filter_reason: str | None
    matched_territory: Territory | None
    matched_territory_slugs: list[str]
    pre_score: int
    matched_keywords: list[str]
    salary: SalaryExtraction
    salary_status: str


def evaluate_pre_detail(
    *,
    title: str,
    team: str | None,
    locations: Sequence[str],
    location_raw: str,
    territories: Sequence[Territory],
    filter_config: FilterConfig,
    workplace_type: str | None = None,
) -> PreDetailResult:
    """Run title exclusion and preliminary territory match before detail fetches."""
    excl = check_title_exclusion(
        title=title,
        team=team,
        excluded_title_keywords=filter_config.excluded_title_keywords,
        excluded_team_keywords=filter_config.excluded_team_keywords,
    )
    if excl:
        return PreDetailResult(passed=False, triage_status="filtered_title", filter_reason=excl)

    t_match = match_territories(
        locations, location_raw, territories, workplace_type=workplace_type
    )
    if t_match.is_placeholder:
        return PreDetailResult(
            passed=True,
            deferred_placeholder=True,
            territory_match=t_match,
        )

    if t_match.matched_territory is None:
        return PreDetailResult(
            passed=False,
            triage_status="filtered_location",
            filter_reason="no_territory_match",
            territory_match=t_match,
        )

    return PreDetailResult(passed=True, territory_match=t_match)


def evaluate_full_job(
    *,
    title: str,
    team: str | None,
    locations: Sequence[str],
    location_raw: str,
    description_text: str | None,
    salary_raw_hint: str | None,
    broad_portal: bool,
    territories: Sequence[Territory],
    filter_config: FilterConfig,
    usd_to_cad: float = 1.38,
    workplace_type: str | None = None,
) -> Stage2Result:
    """Run complete Stage-2 territory, keyword, and salary-floor evaluation."""
    excl = check_title_exclusion(
        title=title,
        team=team,
        excluded_title_keywords=filter_config.excluded_title_keywords,
        excluded_team_keywords=filter_config.excluded_team_keywords,
    )
    if excl:
        return Stage2Result(
            triage_status="filtered_title",
            filter_reason=excl,
            matched_territory=None,
            matched_territory_slugs=[],
            pre_score=0,
            matched_keywords=[],
            salary=SalaryExtraction(),
            salary_status="unlisted",
        )

    t_match = match_territories(
        locations, location_raw, territories, workplace_type=workplace_type
    )
    if t_match.matched_territory is None:
        return Stage2Result(
            triage_status="filtered_location",
            filter_reason="no_territory_match",
            matched_territory=None,
            matched_territory_slugs=[],
            pre_score=0,
            matched_keywords=[],
            salary=SalaryExtraction(),
            salary_status="unlisted",
        )

    matched_territory = t_match.matched_territory
    matched_slugs = [t.slug for t in t_match.matched_territories]

    pre_score, matched_keywords = score_keywords(
        title=title,
        description=description_text,
        team=team,
        positive_keywords=filter_config.positive_keywords,
    )

    if broad_portal and pre_score < filter_config.broad_portal_min_pre_score:
        return Stage2Result(
            triage_status="filtered_keywords",
            filter_reason=f"pre_score_below_{filter_config.broad_portal_min_pre_score}",
            matched_territory=matched_territory,
            matched_territory_slugs=matched_slugs,
            pre_score=pre_score,
            matched_keywords=matched_keywords,
            salary=SalaryExtraction(),
            salary_status="unlisted",
        )

    salary_source_text = "\n".join(
        part for part in (description_text or "", salary_raw_hint or "") if part
    )
    salary = extract_salary(salary_source_text, default_currency=matched_territory.currency)
    salary_status = evaluate_salary_floor(
        salary_min=salary.salary_min,
        salary_max=salary.salary_max,
        salary_currency=salary.salary_currency,
        floor_amount=matched_territory.min_base_salary,
        floor_currency=matched_territory.currency,
        usd_to_cad=usd_to_cad,
    )

    if salary_status == "below_floor":
        return Stage2Result(
            triage_status="filtered_salary",
            filter_reason=(
                f"below_{matched_territory.slug}_floor_{matched_territory.min_base_salary}"
            ),
            matched_territory=matched_territory,
            matched_territory_slugs=matched_slugs,
            pre_score=pre_score,
            matched_keywords=matched_keywords,
            salary=salary,
            salary_status=salary_status,
        )

    return Stage2Result(
        triage_status="pending_flare",
        filter_reason=None,
        matched_territory=matched_territory,
        matched_territory_slugs=matched_slugs,
        pre_score=pre_score,
        matched_keywords=matched_keywords,
        salary=salary,
        salary_status=salary_status,
    )
