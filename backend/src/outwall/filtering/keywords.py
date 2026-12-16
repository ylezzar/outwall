"""Boundary-aware title exclusion filter and weighted positive keyword scorer."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence


def _compile_exclusion_pattern(keyword: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(keyword)}(?![A-Za-z0-9])", re.I)


def _compile_positive_pattern(keyword: str) -> re.Pattern[str]:
    escaped = re.escape(keyword)
    leading = r"(?<![A-Za-z0-9_])"
    if keyword.lower() == "c":
        trailing = r"(?![A-Za-z0-9_+#])"
    elif not keyword[-1].isalnum():
        trailing = r"(?![A-Za-z_])"
    else:
        trailing = r"(?![A-Za-z0-9_])"
    return re.compile(f"{leading}{escaped}{trailing}", re.I)


def check_title_exclusion(
    title: str,
    team: str | None,
    excluded_title_keywords: Sequence[str],
    excluded_team_keywords: Sequence[str],
) -> str | None:
    """Return an exclusion reason if title or team matches an excluded keyword."""
    for kw in excluded_title_keywords:
        if kw and _compile_exclusion_pattern(kw).search(title):
            return f"excluded_title:{kw}"
    if team:
        for kw in excluded_team_keywords:
            if kw and _compile_exclusion_pattern(kw).search(team):
                return f"excluded_team:{kw}"
    return None


def score_keywords(
    title: str,
    description: str | None,
    team: str | None,
    positive_keywords: Mapping[str, int],
) -> tuple[int, list[str]]:
    """Compute weighted positive keyword score and sorted matched keywords."""
    haystack = "\n".join(part for part in (title, team or "", description or "") if part)
    if not haystack.strip():
        return 0, []

    matched: list[tuple[str, int]] = []
    for kw, weight in positive_keywords.items():
        if not kw or weight <= 0:
            continue
        if _compile_positive_pattern(kw).search(haystack):
            matched.append((kw, int(weight)))

    matched.sort(key=lambda pair: (-pair[1], pair[0]))
    total_score = sum(weight for _, weight in matched)
    return total_score, [kw for kw, _ in matched]
