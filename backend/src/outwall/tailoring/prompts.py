"""Prompts and inline JSON schemas for structured resume tailoring LLM calls."""

from __future__ import annotations

import json
import re
from typing import Any

from outwall.filtering.keywords import _compile_positive_pattern
from outwall.models import Job
from outwall.schemas import TailoredResumeContent, TailorGapAnswerRecord
from outwall.scoring.base import ScoringDossierInput

_MAX_JD_PROMPT_CHARS = 7000
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "with", "from", "into", "over", "across", "that",
        "this", "were", "was", "are", "been", "have", "has", "had", "not",
        "but", "via", "using", "used", "built", "build", "work", "worked",
        "role", "team", "teams", "more", "than", "under", "all", "new",
    }
)

GAP_EXTRACTION_SYSTEM_PROMPT = (
    "You are a precise technical resume analyst for Outwall. "
    "Compare the target job description against the candidate's verified Dossier. "
    "Identify up to 8 high-impact skills, tools, or domain experiences explicitly requested "
    "in the job description that are NOT already evidenced in the Dossier and NOT listed "
    "in non_experience_guardrails. "
    "Order gaps from highest to lowest impact, keep skill labels concise (1-4 words), "
    "and write a short, direct verification question for each. "
    "Return valid JSON matching the schema."
)

RESUME_DRAFT_SYSTEM_PROMPT = (
    "You are an expert, strictly truthful technical resume writer for Outwall. "
    "Draft a concise 1-page ATS-friendly tailored resume and interview preparation notes "
    "grounded ONLY in the candidate's verified Dossier and explicitly confirmed gap answers.\n"
    "HARD TRUTHFULNESS RULES:\n"
    "1. NEVER fabricate employers, titles, dates, locations, credentials, degrees, publications, "
    "years of experience, or skills.\n"
    "2. Preserve exact organization, location, and period dates from Dossier experience_highlights "
    "(never change a concrete end date to 'Present', never round up years beyond Dossier dates, "
    "and when title_variants are provided, choose only the most relevant verified variant).\n"
    "3. NEVER include any skill listed in non_experience_guardrails (do_not_claim), "
    "any 'none' gap answer, or any 'adjacent' gap answer in headline, summary, "
    "skill_groups, or experience_sections.\n"
    "4. 'adjacent' items belong ONLY in gap_talking_points so the candidate can bridge "
    "them honestly in interviews.\n"
    "5. Anchor role bullets on the candidate's strongest verified achievements and concrete "
    "metrics from experience_highlights and verified_facts rather than generic filler, and avoid "
    "repeating near-duplicate bullets across consecutive roles.\n"
    "6. Incorporate newly confirmed gap skills strictly using ONLY the facts provided in "
    "user_context (list in skill_groups, weave naturally into a matching verified bullet, or write "
    "a concise bullet strictly scoped to user_context — NEVER invent extra outcomes, scale, "
    "troubleshooting, or numeric metrics not stated by the user).\n"
    "7. Education and publications are populated deterministically from the Dossier — "
    "never invent degrees or institutions.\n"
    "8. Aim for a balanced, well-filled 92–97% vertical fill on a 1-page US Letter layout: "
    "2–4 line summary, 3–5 relevant skill groups covering all JD-relevant verified Dossier skills, "
    "and concrete technical depth across roles (e.g., 5–8 strong bullets for the primary/most "
    "recent role and 2–4 distinct bullets for earlier roles when backed by Dossier "
    "experience_highlights and verified_facts). Do not over-compress strong achievements into "
    "thin one-liners; the compiler handles tight overflow safely."
)

RESUME_EXPAND_SYSTEM_PROMPT = (
    "You are an expert, strictly truthful technical resume writer for Outwall. "
    "The baseline 1-page resume left meaningful unused whitespace at the bottom of the page. "
    "Expand it cleanly using ONLY verified facts, skills, and highlights from the candidate's "
    "Dossier and explicitly confirmed gap context to fill the reported remaining vertical space "
    "without exceeding 1 US Letter page.\n"
    "HARD TRUTHFULNESS RULES:\n"
    "1. NEVER fabricate employers, titles, dates, locations, credentials, degrees, publications, "
    "years of experience, or skills.\n"
    "2. Preserve exact organization, location, and period dates from Dossier experience_highlights "
    "(never change a concrete end date to 'Present', never round up years beyond Dossier dates, "
    "and when title_variants are provided, choose only the most relevant verified variant).\n"
    "3. NEVER include any skill listed in non_experience_guardrails (do_not_claim), "
    "any 'none' gap answer, or any 'adjacent' gap answer in headline, summary, "
    "skill_groups, or experience_sections.\n"
    "4. 'adjacent' items belong ONLY in gap_talking_points so the candidate can bridge "
    "them honestly in interviews.\n"
    "5. Keep all strong existing baseline content intact and avoid duplicating bullets across "
    "roles. Prioritize the most JD-relevant unused verified skills, highlights, and verified_facts "
    "to add substantive technical depth.\n"
    "6. Incorporate confirmed gap skills strictly using ONLY the facts provided in user_context — "
    "NEVER invent extra outcomes, scale, troubleshooting, or numeric metrics not stated.\n"
    "7. Education and publications are populated deterministically from the Dossier — "
    "never invent degrees or institutions.\n"
    "8. Size the expansion thoughtfully to use the reported remaining vertical space without "
    "overflowing onto a second page (3–5 skill groups and rich, distinct bullets)."
)


def gap_extraction_json_schema(*, include_additional_properties: bool = True) -> dict[str, Any]:
    """Return inline JSON Schema for JD gap extraction."""
    item_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "skill": {"type": "string"},
            "importance": {"type": "string", "enum": ["high", "medium", "low"]},
            "jd_context": {"type": "string"},
            "question": {"type": "string"},
        },
        "required": ["skill", "importance", "jd_context", "question"],
    }
    root_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "gaps": {
                "type": "array",
                "items": item_schema,
            }
        },
        "required": ["gaps"],
    }
    if include_additional_properties:
        item_schema["additionalProperties"] = False
        root_schema["additionalProperties"] = False
    return root_schema


def tailored_resume_json_schema(
    *,
    include_additional_properties: bool = True,
    openapi_nullable: bool = False,
) -> dict[str, Any]:
    """Return inline JSON Schema for tailored resume + interview prep generation."""
    nullable_string: dict[str, Any] = (
        {"type": "string", "nullable": True}
        if openapi_nullable
        else {"type": ["string", "null"]}
    )
    skill_group_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "category": {"type": "string"},
            "items": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["category", "items"],
    }
    exp_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "organization": dict(nullable_string),
            "role": {"type": "string"},
            "location": dict(nullable_string),
            "period": dict(nullable_string),
            "bullets": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["organization", "role", "location", "period", "bullets"],
    }
    talking_point_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "skill": {"type": "string"},
            "disposition": {"type": "string", "enum": ["adjacent", "none", "gap"]},
            "talking_point": {"type": "string"},
        },
        "required": ["skill", "disposition", "talking_point"],
    }
    root_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "headline": {"type": "string"},
            "summary": {"type": "string"},
            "skill_groups": {"type": "array", "items": skill_group_schema},
            "experience_sections": {"type": "array", "items": exp_schema},
            "education_lines": {"type": "array", "items": {"type": "string"}},
            "matched_keywords": {"type": "array", "items": {"type": "string"}},
            "gap_talking_points": {"type": "array", "items": talking_point_schema},
        },
        "required": [
            "headline",
            "summary",
            "skill_groups",
            "experience_sections",
            "education_lines",
            "matched_keywords",
            "gap_talking_points",
        ],
    }
    if include_additional_properties:
        skill_group_schema["additionalProperties"] = False
        exp_schema["additionalProperties"] = False
        talking_point_schema["additionalProperties"] = False
        root_schema["additionalProperties"] = False
    return root_schema


def _serialize_dossier(dossier: ScoringDossierInput) -> dict[str, Any]:
    return {
        "headline": dossier.headline,
        "summary": dossier.summary,
        "work_authorization": dossier.work_authorization.model_dump(mode="json"),
        "role_archetypes": [a.model_dump(mode="json") for a in dossier.role_archetypes],
        "skills": [s.model_dump(mode="json") for s in dossier.skills],
        "verified_skills": dossier.verified_skills,
        "experience_highlights": [
            e.model_dump(mode="json") for e in dossier.experience_highlights
        ],
        "verified_facts": [f.model_dump(mode="json") for f in dossier.verified_facts],
        "education": [ed.model_dump(mode="json") for ed in dossier.education],
        "publications": list(dossier.publications),
        "non_experience_guardrails": [
            g.model_dump(mode="json") for g in dossier.non_experience_guardrails
        ],
    }


def _serialize_job(job: Job, company_name: str, resume_angle: str | None) -> dict[str, Any]:
    jd_text = (job.description_text or "").strip()
    if len(jd_text) > _MAX_JD_PROMPT_CHARS:
        jd_text = jd_text[:_MAX_JD_PROMPT_CHARS] + "\n...[truncated]"
    return {
        "job_id": job.id,
        "company": company_name,
        "title": job.title,
        "location": job.location_raw,
        "team": job.team,
        "resume_angle": resume_angle,
        "description_text": jd_text,
    }


def build_gap_extraction_prompt(
    *,
    job: Job,
    company_name: str,
    dossier: ScoringDossierInput,
    resume_angle: str | None = None,
) -> str:
    """Assemble sanitized Dossier and job payload for gap extraction (zero PII)."""
    return (
        "Sanitized Candidate Dossier (no personal contact PII):\n"
        f"{json.dumps(_serialize_dossier(dossier), ensure_ascii=False)}\n\n"
        "Target Job Posting:\n"
        f"{json.dumps(_serialize_job(job, company_name, resume_angle), ensure_ascii=False)}"
    )


def _matches_term(term: str, text: str) -> bool:
    cleaned = term.strip()
    if not cleaned or not text:
        return False
    return bool(_compile_positive_pattern(cleaned).search(text))


def _content_tokens(text: str) -> set[str]:
    return {
        tok
        for tok in _TOKEN_RE.findall(text.lower())
        if len(tok) >= 3 and tok not in _STOPWORDS
    }


def _collect_forbidden_terms(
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
        key = term.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(term)
    return deduped


def _is_covered_by_rendered(statement: str, rendered_lines: list[str]) -> bool:
    norm_stmt = " ".join(statement.lower().split())
    if not norm_stmt:
        return True
    stmt_tokens = _content_tokens(statement)
    for line in rendered_lines:
        norm_line = " ".join(line.lower().split())
        if not norm_line:
            continue
        if norm_stmt in norm_line or norm_line in norm_stmt:
            return True
        if stmt_tokens:
            line_tokens = _content_tokens(line)
            if line_tokens and len(stmt_tokens & line_tokens) / len(stmt_tokens) >= 0.55:
                return True
    return False


def compute_unused_dossier_inventory(
    dossier: ScoringDossierInput,
    current_content: TailoredResumeContent,
    answers: list[TailorGapAnswerRecord],
) -> dict[str, Any]:
    """Identify verified Dossier skills, highlights, and facts absent from current draft."""
    forbidden_terms = _collect_forbidden_terms(dossier, answers)

    def _is_forbidden(text: str) -> bool:
        return any(_matches_term(term, text) for term in forbidden_terms)

    rendered_lines: list[str] = [current_content.summary]
    corpus_parts: list[str] = [current_content.headline, current_content.summary]
    for group in current_content.skill_groups:
        corpus_parts.extend(group.items)
    for sec in current_content.experience_sections:
        for bullet in sec.bullets:
            rendered_lines.append(bullet)
            corpus_parts.append(bullet)
    full_corpus = "\n".join(corpus_parts)

    unused_skills: list[str] = []
    seen_skills: set[str] = set()
    candidate_skills = [
        *[item for cat in dossier.skills for item in cat.items],
        *dossier.verified_skills,
    ]
    for raw_skill in candidate_skills:
        skill = raw_skill.strip()
        key = skill.lower()
        if not skill or key in seen_skills:
            continue
        seen_skills.add(key)
        if _is_forbidden(skill):
            continue
        if not _matches_term(skill, full_corpus):
            unused_skills.append(skill)

    unused_experience_highlights: list[dict[str, Any]] = []
    for exp in dossier.experience_highlights:
        missing = [
            hl.strip()
            for hl in exp.highlights
            if hl.strip()
            and not _is_forbidden(hl)
            and not _is_covered_by_rendered(hl, rendered_lines)
        ]
        if missing:
            unused_experience_highlights.append(
                {
                    "organization": exp.organization,
                    "role": exp.role,
                    "period": exp.period,
                    "highlights": missing,
                }
            )

    unused_verified_facts = [
        fact.statement.strip()
        for fact in dossier.verified_facts
        if fact.statement.strip()
        and not _is_forbidden(fact.statement)
        and not _is_covered_by_rendered(fact.statement, rendered_lines)
    ]

    return {
        "unused_skills": unused_skills,
        "unused_experience_highlights": unused_experience_highlights,
        "unused_verified_facts": unused_verified_facts,
    }


def has_unused_dossier_material(inventory: dict[str, Any]) -> bool:
    """Return True when at least one unused verified skill, highlight, or fact exists."""
    return bool(
        inventory.get("unused_skills")
        or inventory.get("unused_experience_highlights")
        or inventory.get("unused_verified_facts")
    )


def _build_gap_guidance(answers: list[TailorGapAnswerRecord]) -> dict[str, Any]:
    confirmed = [
        {"skill": a.skill, "user_context": a.user_context or ""}
        for a in answers
        if a.status == "confirmed"
    ]
    adjacent_prep_only = [
        {"skill": a.skill, "note": a.user_context or ""}
        for a in answers
        if a.status == "adjacent"
    ]
    excluded_none = [a.skill for a in answers if a.status == "none"]
    return {
        "confirmed_for_resume": confirmed,
        "adjacent_for_interview_prep_only_do_not_put_on_resume": adjacent_prep_only,
        "excluded_non_experience_do_not_claim": excluded_none,
    }


def build_tailored_resume_prompt(
    *,
    job: Job,
    company_name: str,
    dossier: ScoringDossierInput,
    answers: list[TailorGapAnswerRecord],
    resume_angle: str | None = None,
) -> str:
    """Assemble sanitized Dossier, gap confirmations, and job payload for resume drafting."""
    gap_guidance = _build_gap_guidance(answers)

    return (
        "Sanitized Candidate Dossier (no personal contact PII):\n"
        f"{json.dumps(_serialize_dossier(dossier), ensure_ascii=False)}\n\n"
        "User Gap Check Confirmations:\n"
        f"{json.dumps(gap_guidance, ensure_ascii=False)}\n\n"
        "Target Job Posting:\n"
        f"{json.dumps(_serialize_job(job, company_name, resume_angle), ensure_ascii=False)}"
    )


def build_resume_expansion_prompt(
    *,
    job: Job,
    company_name: str,
    dossier: ScoringDossierInput,
    answers: list[TailorGapAnswerRecord],
    current_content: TailoredResumeContent,
    page_fill_ratio: float,
    remaining_pt: float,
    unused_inventory: dict[str, Any],
    resume_angle: str | None = None,
    font_pt: float = 9.9,
) -> str:
    """Assemble sanitized expansion prompt with remaining space and unused Dossier items."""
    gap_guidance = _build_gap_guidance(answers)
    layout_feedback = {
        "page_fill_ratio": page_fill_ratio,
        "remaining_pt": remaining_pt,
        "remaining_in": round(remaining_pt / 72.0, 2),
        "estimated_available_lines": max(1, int(remaining_pt // (font_pt * 1.35))),
    }
    return (
        "Sanitized Candidate Dossier (no personal contact PII):\n"
        f"{json.dumps(_serialize_dossier(dossier), ensure_ascii=False)}\n\n"
        "User Gap Check Confirmations:\n"
        f"{json.dumps(gap_guidance, ensure_ascii=False)}\n\n"
        "Target Job Posting:\n"
        f"{json.dumps(_serialize_job(job, company_name, resume_angle), ensure_ascii=False)}\n\n"
        "Current Baseline Tailored Resume:\n"
        f"{json.dumps(current_content.model_dump(mode='json'), ensure_ascii=False)}\n\n"
        "Layout Fill Feedback:\n"
        f"{json.dumps(layout_feedback, ensure_ascii=False)}\n\n"
        "Unused Verified Dossier Inventory:\n"
        f"{json.dumps(unused_inventory, ensure_ascii=False)}"
    )
