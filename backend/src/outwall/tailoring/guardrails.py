"""Deterministic gap suppression and post-generation truthfulness guardrails."""

from __future__ import annotations

import re

from outwall.filtering.keywords import _compile_positive_pattern
from outwall.schemas import (
    ExperienceHighlight,
    GapTalkingPoint,
    TailoredExperienceSection,
    TailoredSkillGroup,
    TailorGapAnswerRecord,
    TailorGapQuestion,
)
from outwall.scoring.base import ScoringDossierInput
from outwall.tailoring.llm import ExtractedGapItem, TailoredResumePayload

_METRIC_TOKEN_RE = re.compile(
    r"(?:"
    r"\$\s*\d+(?:[.,]\d+)?\s*[kKmMbB]?"
    r"|\b\d+(?:[.,]\d+)?\s*%"
    r"|\b\d+(?:[.,]\d+)?\s*(?:x|ms|us|ns|s|gb|tb|mb|kb|k|m|b)\b"
    r"|\b\d+(?:[.,]\d+)?\s*\+"
    r"|\b\d+(?:[.,]\d+)?\s+(?:years?|yrs?|months?|weeks?|users?|customers?|nodes?|servers?|clusters?|engineers?|teams?|requests?|rps|qps|deployments?|services?|pipelines?)\b"
    r")",
    re.I,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_SKILL_LEADING_FILLER_RE = re.compile(r"^\s*experience\s+(?:with|in)\s+", re.I)
_SKILL_TRAILING_FILLER_RE = re.compile(
    r"\s+(?:programming\s+language|language|experience|framework|library|proficiency|skills?|development)\s*$",
    re.I,
)
_SKILL_PAREN_RE = re.compile(r"\(([^)]*)\)")


def _matches_term(term: str, text: str) -> bool:
    cleaned = term.strip()
    if not cleaned or not text:
        return False
    return bool(_compile_positive_pattern(cleaned).search(text))


def _strip_skill_filler(text: str) -> str:
    value = text.strip()
    while True:
        updated = _SKILL_LEADING_FILLER_RE.sub("", value)
        updated = _SKILL_TRAILING_FILLER_RE.sub("", updated)
        updated = re.sub(r"\s+", " ", updated).strip()
        if updated == value:
            break
        value = updated
    return value


def _core_skill_terms(skill: str) -> list[str]:
    cleaned = skill.strip()
    if not cleaned:
        return []
    candidates: list[str] = [cleaned]
    for inner in _SKILL_PAREN_RE.findall(cleaned):
        stripped_inner = _strip_skill_filler(inner)
        if stripped_inner:
            candidates.append(stripped_inner)
    core = _strip_skill_filler(_SKILL_PAREN_RE.sub(" ", cleaned))
    if core:
        candidates.append(core)

    terms: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = candidate.lower()
        if candidate and key not in seen:
            seen.add(key)
            terms.append(candidate)
    return terms


def _skill_present(skill: str, text: str) -> bool:
    if not text:
        return False
    return any(_matches_term(term, text) for term in _core_skill_terms(skill))


def _pick_skill_group_index(groups: list[TailoredSkillGroup]) -> int | None:
    if not groups:
        return None
    for idx, group in enumerate(groups):
        if "language" in group.category.lower():
            return idx
    for idx, group in enumerate(groups):
        cat = group.category.lower()
        if "skill" in cat or "technical" in cat:
            return idx
    return 0


def _collect_dossier_known_terms_and_corpus(
    dossier: ScoringDossierInput,
) -> tuple[list[str], str]:
    terms: list[str] = []
    corpus_parts: list[str] = []

    if dossier.headline:
        corpus_parts.append(dossier.headline)
    if dossier.summary:
        corpus_parts.append(dossier.summary)

    for skill in dossier.verified_skills:
        if skill.strip():
            terms.append(skill.strip())
            corpus_parts.append(skill.strip())

    for cat in dossier.skills:
        for item in cat.items:
            if item.strip():
                terms.append(item.strip())
                corpus_parts.append(item.strip())

    for arch in dossier.role_archetypes:
        for strength in arch.key_strengths:
            if strength.strip():
                terms.append(strength.strip())
                corpus_parts.append(strength.strip())

    for exp in dossier.experience_highlights:
        corpus_parts.append(exp.role)
        for tech in exp.technologies:
            if tech.strip():
                terms.append(tech.strip())
                corpus_parts.append(tech.strip())
        for bullet in exp.highlights:
            corpus_parts.append(bullet)

    for fact in dossier.verified_facts:
        corpus_parts.append(fact.statement)
        for tag in fact.tags:
            if tag.strip():
                terms.append(tag.strip())
                corpus_parts.append(tag.strip())

    return terms, "\n".join(corpus_parts)


def _collect_suppressed_guardrail_terms(dossier: ScoringDossierInput) -> list[str]:
    terms: list[str] = []
    for guardrail in dossier.non_experience_guardrails:
        if not (guardrail.do_not_ask_again or guardrail.do_not_claim):
            continue
        if guardrail.skill.strip():
            terms.append(guardrail.skill.strip())
        for kw in guardrail.keywords:
            if kw.strip():
                terms.append(kw.strip())
    return terms


def _is_suppressed_gap(
    skill: str,
    known_terms: list[str],
    known_corpus: str,
    guardrail_terms: list[str],
) -> bool:
    norm = skill.strip().lower()
    if not norm:
        return True

    for known in known_terms:
        if known.strip().lower() == norm:
            return True
    if _matches_term(skill, known_corpus):
        return True

    for g_term in guardrail_terms:
        g_norm = g_term.strip().lower()
        if not g_norm:
            continue
        if g_norm == norm:
            return True
        if _matches_term(g_term, skill) or _matches_term(skill, g_term):
            return True

    return False


def filter_extracted_gaps(
    candidates: list[ExtractedGapItem],
    dossier: ScoringDossierInput,
    *,
    max_questions: int = 5,
) -> list[TailorGapQuestion]:
    """Suppress Dossier-known and non_experience skills and cap at max_questions."""
    known_terms, known_corpus = _collect_dossier_known_terms_and_corpus(dossier)
    guardrail_terms = _collect_suppressed_guardrail_terms(dossier)

    filtered: list[TailorGapQuestion] = []
    seen: set[str] = set()
    limit = max(0, max_questions)

    for item in candidates:
        if len(filtered) >= limit:
            break
        skill = item.skill.strip()
        lowered = skill.lower()
        if not skill or lowered in seen:
            continue
        if _is_suppressed_gap(skill, known_terms, known_corpus, guardrail_terms):
            continue
        seen.add(lowered)
        filtered.append(
            TailorGapQuestion(
                id=f"gap-{len(filtered) + 1}",
                skill=skill,
                importance=item.importance,
                jd_context=item.jd_context.strip(),
                question=item.question.strip(),
            )
        )

    return filtered


def _collect_forbidden_resume_terms(
    dossier: ScoringDossierInput,
    answers: list[TailorGapAnswerRecord],
) -> list[str]:
    terms: list[str] = []
    for guardrail in dossier.non_experience_guardrails:
        if not guardrail.do_not_claim:
            continue
        if guardrail.skill.strip():
            terms.append(guardrail.skill.strip())
        for kw in guardrail.keywords:
            if kw.strip():
                terms.append(kw.strip())

    for ans in answers:
        if ans.status in ("none", "adjacent") and ans.skill.strip():
            terms.append(ans.skill.strip())

    deduped: list[str] = []
    seen: set[str] = set()
    for term in terms:
        lowered = term.lower()
        if lowered not in seen:
            seen.add(lowered)
            deduped.append(term)
    return deduped


def _contains_any_forbidden(text: str, forbidden_terms: list[str]) -> bool:
    return any(_matches_term(term, text) for term in forbidden_terms)


def _strip_forbidden_sentences(text: str, forbidden_terms: list[str]) -> str:
    sentences = _SENTENCE_SPLIT_RE.split(text.strip())
    kept = [s for s in sentences if s and not _contains_any_forbidden(s, forbidden_terms)]
    return " ".join(kept).strip()


def _extract_metric_tokens(text: str) -> set[str]:
    return {" ".join(m.group(0).lower().split()) for m in _METRIC_TOKEN_RE.finditer(text)}


def _norm_label(value: str | None) -> str:
    return " ".join((value or "").strip().lower().split())


def _match_dossier_role(
    section: TailoredExperienceSection,
    roles: list[ExperienceHighlight],
) -> tuple[ExperienceHighlight | None, bool]:
    """Match an LLM experience section to a verified Dossier role.

    Returns (matched_role, should_drop). When roles is non-empty and the LLM invents
    an organization that matches no verified Dossier organization, should_drop is True.
    """
    if not roles:
        return None, False

    sec_org = _norm_label(section.organization)
    sec_role = _norm_label(section.role)

    def _org_matches(d_org: str) -> bool:
        if not sec_org or not d_org:
            return False
        return sec_org == d_org or sec_org in d_org or d_org in sec_org

    def _role_matches(d_exp: ExperienceHighlight) -> bool:
        candidates = [
            _norm_label(d_exp.role),
            *(_norm_label(v) for v in d_exp.title_variants.values()),
        ]
        return any(
            c and sec_role and (c == sec_role or c in sec_role or sec_role in c)
            for c in candidates
        )

    if sec_org:
        org_candidates = [d for d in roles if _org_matches(_norm_label(d.organization))]
        if not org_candidates:
            # Allow matching if Dossier contains an org-less entry with matching role
            no_org_role_matches = [
                d for d in roles if not _norm_label(d.organization) and _role_matches(d)
            ]
            if no_org_role_matches:
                return no_org_role_matches[0], False
            return None, True
        for candidate in org_candidates:
            if _role_matches(candidate):
                return candidate, False
        if len(org_candidates) == 1:
            return org_candidates[0], False
        return org_candidates[0], False

    role_candidates = [d for d in roles if _role_matches(d)]
    if role_candidates:
        return role_candidates[0], False
    return None, False


def enforce_tailored_guardrails(
    payload: TailoredResumePayload,
    dossier: ScoringDossierInput,
    answers: list[TailorGapAnswerRecord],
) -> TailoredResumePayload:
    """Enforce do_not_claim, adjacent/none exclusions, and no-fabricated-metrics rules."""
    forbidden_terms = _collect_forbidden_resume_terms(dossier, answers)
    known_terms, known_corpus = _collect_dossier_known_terms_and_corpus(dossier)
    verified_metrics = _extract_metric_tokens(known_corpus)
    for ans in answers:
        if ans.status == "confirmed" and ans.user_context:
            verified_metrics.update(_extract_metric_tokens(ans.user_context))

    # Track confirmed skills in this session for which the user supplied no numeric metrics.
    metricless_confirmed: list[TailorGapAnswerRecord] = [
        ans
        for ans in answers
        if ans.status == "confirmed"
        and not _extract_metric_tokens(ans.user_context or "")
    ]

    # 1. Sanitize headline & summary
    headline = payload.headline.strip()
    if _contains_any_forbidden(headline, forbidden_terms):
        headline = (dossier.headline or "Senior Software Engineer").strip()

    summary = _strip_forbidden_sentences(payload.summary, forbidden_terms)
    if metricless_confirmed and summary:
        kept_sentences: list[str] = []
        for sentence in _SENTENCE_SPLIT_RE.split(summary):
            if not sentence:
                continue
            sentence_metrics = _extract_metric_tokens(sentence)
            unverified = sentence_metrics - verified_metrics
            mentions_metricless = any(
                _skill_present(ans.skill, sentence) for ans in metricless_confirmed
            )
            if mentions_metricless and unverified:
                continue
            kept_sentences.append(sentence)
        summary = " ".join(kept_sentences).strip()
    if not summary:
        summary = (
            dossier.summary
            or f"Experienced engineer aligned with {headline} requirements."
        ).strip()

    # 2. Sanitize skill groups
    clean_groups: list[TailoredSkillGroup] = []
    for group in payload.skill_groups:
        items = [
            item.strip()
            for item in group.items
            if item.strip() and not _contains_any_forbidden(item, forbidden_terms)
        ]
        if items:
            clean_groups.append(TailoredSkillGroup(category=group.category.strip(), items=items))

    # Ensure confirmed skills remain available in an existing group if stripped/omitted
    present_skills_text = " ".join(item for g in clean_groups for item in g.items)
    for ans in answers:
        if ans.status != "confirmed" or not ans.skill.strip():
            continue
        if _contains_any_forbidden(ans.skill, forbidden_terms):
            continue
        if _skill_present(ans.skill, present_skills_text):
            continue
        core_terms = _core_skill_terms(ans.skill)
        label = core_terms[-1] if core_terms else ans.skill.strip()
        if _contains_any_forbidden(label, forbidden_terms):
            continue
        target_idx = _pick_skill_group_index(clean_groups)
        if target_idx is None:
            clean_groups.append(
                TailoredSkillGroup(category="Technical Skills", items=[label])
            )
        else:
            target = clean_groups[target_idx]
            clean_groups[target_idx] = TailoredSkillGroup(
                category=target.category,
                items=[*target.items, label],
            )
        present_skills_text = f"{present_skills_text} {label}".strip()

    # 3. Sanitize experience bullets and lock org/location/period to verified Dossier roles
    clean_sections: list[TailoredExperienceSection] = []
    for section in payload.experience_sections:
        matched_role, should_drop = _match_dossier_role(
            section, dossier.experience_highlights
        )
        if should_drop:
            continue

        clean_bullets: list[str] = []
        for bullet in section.bullets:
            text = bullet.strip()
            if not text or _contains_any_forbidden(text, forbidden_terms):
                continue

            bullet_metrics = _extract_metric_tokens(text)
            unverified_metrics = bullet_metrics - verified_metrics
            matched_metricless = [
                ans for ans in metricless_confirmed if _skill_present(ans.skill, text)
            ]
            if matched_metricless and unverified_metrics:
                ans = matched_metricless[0]
                if ans.user_context:
                    clean_bullets.append(f"Applied {ans.skill}: {ans.user_context}")
                # If no user_context was supplied, drop the fabricated-metric bullet;
                # the skill stays listed cleanly in skill_groups.
                continue
            clean_bullets.append(text)

        locked_org = matched_role.organization if matched_role else section.organization
        locked_loc = matched_role.location if matched_role else section.location
        locked_period = matched_role.period if matched_role else section.period
        verified_role_title = section.role.strip()
        if matched_role is not None:
            allowed_titles = [
                matched_role.role,
                *(v for v in matched_role.title_variants.values() if v.strip()),
            ]
            if not any(_norm_label(t) == _norm_label(verified_role_title) for t in allowed_titles):
                verified_role_title = matched_role.role

        clean_sections.append(
            TailoredExperienceSection(
                organization=locked_org,
                role=verified_role_title,
                location=locked_loc,
                period=locked_period,
                bullets=clean_bullets,
            )
        )

    # 4. Deterministic education & publications from verified Dossier (never LLM-invented)
    verified_education = list(dossier.education)
    verified_publications = list(dossier.publications)
    clean_education_lines: list[str] = []
    clean_keywords = [
        kw.strip()
        for kw in payload.matched_keywords
        if kw.strip() and not _contains_any_forbidden(kw, forbidden_terms)
    ]

    # 5. Ensure adjacent items are represented in gap_talking_points
    talking_points = list(payload.gap_talking_points)
    existing_tp_skills = {tp.skill.strip().lower() for tp in talking_points}
    for ans in answers:
        if ans.status == "adjacent" and ans.skill.strip().lower() not in existing_tp_skills:
            note = ans.user_context or (
                f"Highlight transferable fundamentals related to {ans.skill} "
                "without overclaiming."
            )
            talking_points.append(
                GapTalkingPoint(
                    skill=ans.skill,
                    disposition="adjacent",
                    talking_point=note,
                )
            )
            existing_tp_skills.add(ans.skill.strip().lower())

    return TailoredResumePayload(
        headline=headline,
        summary=summary,
        skill_groups=clean_groups,
        experience_sections=clean_sections,
        education=verified_education,
        publications=verified_publications,
        education_lines=clean_education_lines,
        matched_keywords=clean_keywords,
        gap_talking_points=talking_points,
    )
