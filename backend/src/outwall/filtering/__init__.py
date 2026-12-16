"""Deterministic Stage-2 territory, keyword, and salary-parity filtering."""

from outwall.filtering.keywords import check_title_exclusion, score_keywords
from outwall.filtering.pipeline import (
    FilterConfig,
    PreDetailResult,
    Stage2Result,
    evaluate_full_job,
    evaluate_pre_detail,
    filter_config_from_defaults,
)
from outwall.filtering.salary import SalaryExtraction, evaluate_salary_floor, extract_salary
from outwall.filtering.territory import (
    TerritoryMatchResult,
    is_placeholder_location,
    match_territories,
)

__all__ = [
    "FilterConfig",
    "PreDetailResult",
    "SalaryExtraction",
    "Stage2Result",
    "TerritoryMatchResult",
    "check_title_exclusion",
    "evaluate_full_job",
    "evaluate_pre_detail",
    "evaluate_salary_floor",
    "extract_salary",
    "filter_config_from_defaults",
    "is_placeholder_location",
    "match_territories",
    "score_keywords",
]
