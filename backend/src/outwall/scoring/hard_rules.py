"""Deterministic hard-rule Red Flare enforcement for Dealbreakers and Guardrails."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from outwall.filtering.keywords import _compile_positive_pattern
from outwall.schemas import FlareScoreOutput, NonExperienceGuardrail, WorkAuthorization

_RED_FLARE_MAX_SCORE = 35

_EEO_OR_BENIGN_LINE_RE = re.compile(
    r"(?:"
    r"equal\s+opportunity\s+employer"
    r"|without\s+regard\s+to\b[^.\n]*\bcitizenship"
    r"|regardless\s+of\b[^.\n]*\bcitizenship"
    r"|\bcorporate\s+citizen(?:ship)?\b"
    r"|\bgood\s+citizen\b"
    r"|\bglobal\s+citizen\b"
    r")",
    re.I,
)

_CITIZEN_OR_PR_RE = re.compile(
    r"\b(?:u\.?\s*s\.?|united\s+states)\s+citizens?\s+or\s+(?:lawful\s+)?permanent\s+residents?\b"
    r"|\b(?:u\.?\s*s\.?|united\s+states)\s+citizens?\s+or\s+green\s+card\b",
    re.I,
)

_US_CITIZENSHIP_REQ_RE = re.compile(
    r"(?:"
    r"\bmust\s+be\s+(?:a\s+)?(?:u\.?\s*s\.?|united\s+states)\s+citizen\b"
    r"|\b(?:u\.?\s*s\.?|united\s+states)\s+citizenship\s+(?:is\s+)?required\b"
    r"|\brequires?\s+(?:u\.?\s*s\.?|united\s+states)\s+citizenship\b"
    r"|\b(?:u\.?\s*s\.?|united\s+states)\s+citizens?\s+only\b"
    r"|\bonly\s+(?:u\.?\s*s\.?|united\s+states)\s+citizens\b"
    r"|\bproof\s+of\s+(?:u\.?\s*s\.?|united\s+states)\s+citizenship\b"
    r")",
    re.I,
)

_CLEARANCE_REQ_RE = re.compile(
    r"\b(?:"
    r"ts\s*/\s*sci"
    r"|top\s+secret(?:\s+(?:security\s+)?clearance)?"
    r"|secret\s+(?:security\s+)?clearance"
    r"|security\s+clearance(?:\s+(?:is\s+)?required)?"
    r"|dod\s+(?:security\s+)?clearance"
    r"|active\s+(?:[a-z/]+\s+){0,2}clearance"
    r"|ability\s+to\s+obtain\s+(?:and\s+maintain\s+)?(?:a\s+)?(?:[a-z/]+\s+){0,2}clearance"
    r"|(?:ci|full[- ]scope)\s+polygraph"
    r"|[ql]\s+clearance"
    r")\b",
    re.I,
)

_ITAR_REQ_RE = re.compile(
    r"\b(?:"
    r"itar"
    r"|ear\s+(?:export\s+control|compliance)"
    r"|(?:u\.?\s*s\.?|united\s+states)\s+person\s+"
    r"(?:as\s+defined|under\s+(?:itar|ear)|status\s+required|required)"
    r"|export\s+control(?:led)?\s+(?:data|technology|program)\b[^.\n]*"
    r"\b(?:u\.?\s*s\.?|united\s+states)\s+person"
    r")",
    re.I,
)

_PREFERRED_HEADING_RE = re.compile(
    r"^\s*(?:#+\s*)?(?:preferred|nice[- ]to[- ]have|bonus|desired|optional)\b",
    re.I,
)
_MANDATORY_HEADING_RE = re.compile(
    r"^\s*(?:#+\s*)?(?:minimum|basic|required|requirements|qualifications|"
    r"must[- ]have|core\s+requirements)\b",
    re.I,
)
_PREFERRED_CUE_RE = re.compile(
    r"\b(?:nice[- ]to[- ]have|preferred|bonus|plus|optional|desired|"
    r"familiarity\s+(?:is\s+)?a\s+plus)\b",
    re.I,
)
_MANDATORY_CUE_RE = re.compile(
    r"\b(?:required|must\s+have|minimum|years?\s+of|proficient\s+in|"
    r"expertise\s+in|hands[- ]on\s+experience\s+with)\b",
    re.I,
)


@dataclass(slots=True)
class HardRuleResult:
    """Result of deterministic hard-rule evaluation and any Red Flare override."""

    output: FlareScoreOutput
    triggered: bool
    reasons: list[str] = field(default_factory=list)


def _strip_benign_clauses(text: str) -> str:
    kept_lines: list[str] = []
    for line in text.splitlines():
        if _EEO_OR_BENIGN_LINE_RE.search(line):
            continue
        cleaned_line = _CITIZEN_OR_PR_RE.sub("", line)
        kept_lines.append(cleaned_line)
    return "\n".join(kept_lines)


def _segment_description(description_text: str) -> tuple[list[str], list[str], list[str], bool]:
    mandatory_lines: list[str] = []
    preferred_lines: list[str] = []
    neutral_lines: list[str] = []
    current_section = "neutral"
    saw_heading = False

    for raw_line in description_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _PREFERRED_HEADING_RE.match(line):
            current_section = "preferred"
            saw_heading = True
            preferred_lines.append(line)
            continue
        if _MANDATORY_HEADING_RE.match(line):
            current_section = "mandatory"
            saw_heading = True
            mandatory_lines.append(line)
            continue

        if current_section == "preferred":
            preferred_lines.append(line)
        elif current_section == "mandatory":
            mandatory_lines.append(line)
        else:
            neutral_lines.append(line)

    return mandatory_lines, preferred_lines, neutral_lines, saw_heading


def _match_guardrail(
    guardrail: NonExperienceGuardrail,
    *,
    title: str,
    description_text: str,
) -> bool:
    patterns = [_compile_positive_pattern(kw) for kw in guardrail.keywords if kw.strip()]
    if not patterns:
        return False

    if any(pat.search(title) for pat in patterns):
        return True
    if not description_text.strip():
        return False

    if not guardrail.require_mandatory_context:
        return any(pat.search(description_text) for pat in patterns)

    mandatory_lines, _preferred_lines, neutral_lines, saw_heading = _segment_description(
        description_text
    )

    for line in mandatory_lines:
        if any(pat.search(line) for pat in patterns) and not _PREFERRED_CUE_RE.search(line):
            return True

    for line in neutral_lines:
        if not any(pat.search(line) for pat in patterns):
            continue
        if _PREFERRED_CUE_RE.search(line):
            continue
        if _MANDATORY_CUE_RE.search(line) or not saw_heading:
            return True

    return False


def _is_salary_below_floor(
    *,
    salary_status: str,
    salary_max: int | None,
    salary_currency: str | None,
    matched_territory_floor: int | None,
    floor_currency: str | None,
    usd_to_cad: float,
) -> bool:
    if salary_status == "below_floor":
        return True
    if salary_status == "unlisted":
        return False
    if salary_max is None or matched_territory_floor is None or not floor_currency:
        return False

    src_cur = (salary_currency or floor_currency).upper()
    dst_cur = floor_currency.upper()
    effective_max = float(salary_max)
    if src_cur == "USD" and dst_cur == "CAD":
        effective_max *= usd_to_cad
    elif src_cur == "CAD" and dst_cur == "USD":
        effective_max /= usd_to_cad
    return effective_max < float(matched_territory_floor)


def apply_hard_rules(
    output: FlareScoreOutput,
    *,
    title: str,
    description_text: str | None,
    work_authorization: WorkAuthorization | None = None,
    non_experience_guardrails: list[NonExperienceGuardrail] | None = None,
    salary_status: str = "unlisted",
    salary_max: int | None = None,
    salary_currency: str | None = None,
    matched_territory_floor: int | None = None,
    floor_currency: str | None = None,
    usd_to_cad: float = 1.38,
) -> HardRuleResult:
    """Enforce deterministic Red Flare rules over any LLM or manual score output."""
    work_auth = work_authorization or WorkAuthorization()
    guardrails = non_experience_guardrails or []
    full_text = "\n".join(part for part in (title, description_text or "") if part)
    sanitized_text = _strip_benign_clauses(full_text)

    reasons: list[str] = []

    if not work_auth.us_citizen and _US_CITIZENSHIP_REQ_RE.search(sanitized_text):
        reasons.append("Hard rule: US Citizenship required (not held in Dossier)")

    has_clearance = work_auth.has_security_clearance or bool(work_auth.security_clearances)
    if not has_clearance and _CLEARANCE_REQ_RE.search(sanitized_text):
        reasons.append("Hard rule: Security clearance required (not held in Dossier)")

    itar_ok = work_auth.itar_eligible or work_auth.us_citizen
    if not itar_ok and _ITAR_REQ_RE.search(sanitized_text):
        reasons.append("Hard rule: ITAR / EAR U.S. Person requirement")

    for guardrail in guardrails:
        if _match_guardrail(
            guardrail, title=title, description_text=description_text or ""
        ):
            detail = f" ({guardrail.reason})" if guardrail.reason else ""
            reasons.append(
                f"Hard rule: Missing mandatory non-experience skill '{guardrail.skill}'{detail}"
            )

    if _is_salary_below_floor(
        salary_status=salary_status,
        salary_max=salary_max,
        salary_currency=salary_currency,
        matched_territory_floor=matched_territory_floor,
        floor_currency=floor_currency,
        usd_to_cad=usd_to_cad,
    ):
        reasons.append("Hard rule: Compensation ceiling is below matched territory floor")

    if not reasons:
        return HardRuleResult(output=output, triggered=False, reasons=[])

    merged_dealbreakers = list(output.dealbreakers)
    seen = {d.strip().lower() for d in merged_dealbreakers if d.strip()}
    for reason in reasons:
        if reason.lower() not in seen:
            seen.add(reason.lower())
            merged_dealbreakers.append(reason)

    overridden = FlareScoreOutput(
        score=min(output.score, _RED_FLARE_MAX_SCORE),
        flare="red",
        landing_odds="Skip",
        best_archetype=output.best_archetype,
        dealbreakers=merged_dealbreakers,
        why_fit=output.why_fit,
        main_gap=output.main_gap,
        resume_angle=output.resume_angle,
    )
    return HardRuleResult(output=overridden, triggered=True, reasons=reasons)
