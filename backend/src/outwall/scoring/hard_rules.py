"""Deterministic hard-rule Red Flare enforcement for Dealbreakers and Guardrails."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from outwall.filtering.keywords import _compile_positive_pattern
from outwall.schemas import (
    EducationEntry,
    FlareScoreOutput,
    NonExperienceGuardrail,
    WorkAuthorization,
)
from outwall.services.experience import highest_degree_rank

_RED_FLARE_MAX_SCORE = 35
_AMBER_FLARE_MAX_SCORE = 74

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


_COMPANY_HISTORY_RE = re.compile(
    r"(?:"
    r"\bfor\s+(?:over\s+|more\s+than\s+|nearly\s+|almost\s+)?\d+\+?\s+(?:years?|yrs?)\b"
    r"|\bin\s+business\b"
    r"|\byears?\s+ago\b"
    r"|\bpast\s+\d+\+?\s+(?:years?|yrs?)\b"
    r"|\blast\s+\d+\+?\s+(?:years?|yrs?)\b"
    r"|\bfounded\b"
    r"|\bhistory\s+of\b"
    r"|\bwarranty\b"
    r"|\bvesting\b"
    r")",
    re.I,
)

_YOE_RANGE_RE = re.compile(
    r"(?<![A-Za-z0-9])(\d{1,2})\s*(?:[-–—]|\bto\b)\s*(\d{1,2})\+?\s*(?:years?|yrs?)(?:'s?)?\b",
    re.I,
)
_YOE_SINGLE_RE = re.compile(
    r"(?P<prefix>\b(?:minimum(?:\s+of)?|at\s+least|over|more\s+than)\s+)?"
    r"(?<![A-Za-z0-9])(?P<years>\d{1,2})\s*"
    r"(?P<suffix>\+|or\s+more)?\s*(?:years?|yrs?)(?:'s?)?\b",
    re.I,
)
_YOE_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"experience|exp\.?|background|hands[- ]on|industry|professional|relevant|"
    r"working|developing|building|engineering|designing|leading|architecting|"
    r"programming|software|systems|networking|kernel|linux|cloud|security|"
    r"embedded|firmware|hardware|distributed|production|career"
    r")\b",
    re.I,
)
_DEGREE_PHD_RE = re.compile(r"\b(?:ph\.?\s*d\.?|doctorate|doctoral|d\.?\s*phil\.?)\b", re.I)
_DEGREE_MS_RE = re.compile(
    r"\b(?:m\.?\s*a\.?\s*sc\.?|m\.?\s*sc\.?|m\.?\s*s\.?|m\.?\s*eng\.?|master'?s?|mba)\b",
    re.I,
)
_DEGREE_BS_RE = re.compile(
    r"\b(?:b\.?\s*a\.?\s*sc\.?|b\.?\s*sc\.?|b\.?\s*s\.?|b\.?\s*eng\.?|bachelor'?s?|b\.?\s*a\.?)\b",
    re.I,
)
_CLAUSE_SPLIT_RE = re.compile(r"\s*(?:[,;]|\bor\b|/)\s*", re.I)


@dataclass(slots=True)
class HardRuleResult:
    """Result of deterministic hard-rule evaluation and any Flare override/cap."""

    output: FlareScoreOutput
    triggered: bool
    reasons: list[str] = field(default_factory=list)
    severity: Literal["none", "amber", "red"] = "none"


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


def _degree_tier(text: str) -> int | None:
    if _DEGREE_PHD_RE.search(text):
        return 3
    if _DEGREE_MS_RE.search(text):
        return 2
    if _DEGREE_BS_RE.search(text):
        return 1
    return None


def _extract_clause_years(clause: str) -> int | None:
    if _COMPANY_HISTORY_RE.search(clause):
        return None

    # Prefer range lower bound (e.g., "7-10 years" -> 7)
    range_match = _YOE_RANGE_RE.search(clause)
    if range_match:
        low = int(range_match.group(1))
        high = int(range_match.group(2))
        if 1 <= low <= 30 and high >= low:
            return low
        return None

    match = _YOE_SINGLE_RE.search(clause)
    if not match:
        return None
    years = int(match.group("years"))
    if not (1 <= years <= 30):
        return None
    return years


def _extract_line_yoe(
    line: str,
    *,
    cand_degree_rank: int,
    in_mandatory: bool = False,
    has_degree_context: bool = False,
) -> int | None:
    if _PREFERRED_CUE_RE.search(line) or _COMPANY_HISTORY_RE.search(line):
        return None

    # Check degree-equivalency tracks (e.g., "BS + 10 yrs, MS + 8 yrs, or PhD + 5 yrs")
    if has_degree_context or _degree_tier(line) is not None:
        clauses = _CLAUSE_SPLIT_RE.split(line)
        degree_tracks: list[tuple[int, int]] = []
        for clause in clauses:
            tier = _degree_tier(clause)
            yrs = _extract_clause_years(clause)
            if tier is not None and yrs is not None:
                degree_tracks.append((tier, yrs))
        if len(degree_tracks) >= 2:
            qualifying = [yrs for tier, yrs in degree_tracks if tier <= cand_degree_rank]
            if qualifying:
                return min(qualifying)
            return min(yrs for _tier, yrs in degree_tracks)

    # Check range patterns first across the line
    range_vals: list[int] = []
    for rm in _YOE_RANGE_RE.finditer(line):
        low = int(rm.group(1))
        high = int(rm.group(2))
        if 1 <= low <= 30 and high >= low and (in_mandatory or _YOE_CONTEXT_RE.search(line)):
            range_vals.append(low)
    if range_vals:
        return max(range_vals)

    # Single year counts require either an explicit requirement cue or experience context
    single_vals: list[int] = []
    has_context = bool(
        in_mandatory or _YOE_CONTEXT_RE.search(line) or _degree_tier(line) is not None
    )
    for sm in _YOE_SINGLE_RE.finditer(line):
        years = int(sm.group("years"))
        if not (1 <= years <= 30):
            continue
        has_req_marker = bool(sm.group("prefix") or sm.group("suffix"))
        if has_context and (has_req_marker or "experience" in line.lower()):
            single_vals.append(years)
    return max(single_vals) if single_vals else None


def extract_required_years_of_experience(
    description_text: str | None,
    *,
    education: Sequence[EducationEntry] | None = None,
) -> int | None:
    """Extract highest mandatory years-of-experience requirement from a job description."""
    if not description_text or not description_text.strip():
        return None

    mandatory_lines, _preferred_lines, neutral_lines, _saw_heading = _segment_description(
        description_text
    )
    cand_degree_rank = highest_degree_rank(education)

    found: list[int] = []
    for line in mandatory_lines:
        yrs = _extract_line_yoe(line, cand_degree_rank=cand_degree_rank, in_mandatory=True)
        if yrs is not None:
            found.append(yrs)
    for line in neutral_lines:
        yrs = _extract_line_yoe(line, cand_degree_rank=cand_degree_rank, in_mandatory=False)
        if yrs is not None:
            found.append(yrs)

    return max(found) if found else None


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
    effective_yoe: int | None = None,
    yoe_green_max_overage: int = 2,
    yoe_amber_max_overage: int = 4,
    education: Sequence[EducationEntry] | None = None,
) -> HardRuleResult:
    """Enforce deterministic Red and Amber hard rules over any LLM or manual score output."""
    work_auth = work_authorization or WorkAuthorization()
    guardrails = non_experience_guardrails or []
    full_text = "\n".join(part for part in (title, description_text or "") if part)
    sanitized_text = _strip_benign_clauses(full_text)

    red_reasons: list[str] = []

    if not work_auth.us_citizen and _US_CITIZENSHIP_REQ_RE.search(sanitized_text):
        red_reasons.append("Hard rule: US Citizenship required (not held in Dossier)")

    has_clearance = work_auth.has_security_clearance or bool(work_auth.security_clearances)
    if not has_clearance and _CLEARANCE_REQ_RE.search(sanitized_text):
        red_reasons.append("Hard rule: Security clearance required (not held in Dossier)")

    itar_ok = work_auth.itar_eligible or work_auth.us_citizen
    if not itar_ok and _ITAR_REQ_RE.search(sanitized_text):
        red_reasons.append("Hard rule: ITAR / EAR U.S. Person requirement")

    for guardrail in guardrails:
        if _match_guardrail(
            guardrail, title=title, description_text=description_text or ""
        ):
            detail = f" ({guardrail.reason})" if guardrail.reason else ""
            red_reasons.append(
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
        red_reasons.append("Hard rule: Compensation ceiling is below matched territory floor")

    required_yoe: int | None = None
    max_green: int | None = None
    max_amber: int | None = None
    if effective_yoe is not None:
        max_green = effective_yoe + yoe_green_max_overage
        max_amber = effective_yoe + yoe_amber_max_overage
        required_yoe = extract_required_years_of_experience(
            description_text, education=education
        )
        if required_yoe is not None and required_yoe > max_amber:
            red_reasons.append(
                f"Hard rule: Requires {required_yoe}+ years of experience "
                f"(exceeds Red ceiling of {max_amber} yrs for {effective_yoe} effective YoE)"
            )

    if red_reasons:
        merged_dealbreakers = list(output.dealbreakers)
        seen = {d.strip().lower() for d in merged_dealbreakers if d.strip()}
        for reason in red_reasons:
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
        return HardRuleResult(
            output=overridden, triggered=True, reasons=red_reasons, severity="red"
        )

    if (
        effective_yoe is not None
        and max_green is not None
        and max_amber is not None
        and required_yoe is not None
        and max_green < required_yoe <= max_amber
        and output.flare == "green"
    ):
        amber_reason = (
            f"Hard rule (Amber cap): Role requires {required_yoe}+ years of experience "
            f"(Amber band {max_green + 1}–{max_amber} yrs for {effective_yoe} effective YoE)"
        )
        gap_note = (
            f"[Experience cap: requires {required_yoe}+ yrs vs {effective_yoe} effective YoE]"
        )
        updated_gap = (
            output.main_gap
            if gap_note.lower() in output.main_gap.lower()
            else f"{output.main_gap} {gap_note}"
        )
        capped = FlareScoreOutput(
            score=min(output.score, _AMBER_FLARE_MAX_SCORE),
            flare="amber",
            landing_odds="Stretch",
            best_archetype=output.best_archetype,
            dealbreakers=list(output.dealbreakers),
            why_fit=output.why_fit,
            main_gap=updated_gap,
            resume_angle=output.resume_angle,
        )
        return HardRuleResult(
            output=capped, triggered=True, reasons=[amber_reason], severity="amber"
        )

    return HardRuleResult(output=output, triggered=False, reasons=[], severity="none")
