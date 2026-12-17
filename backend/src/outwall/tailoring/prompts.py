"""Prompts and inline JSON schemas for structured resume tailoring LLM calls."""

from __future__ import annotations

import json
from typing import Any

from outwall.models import Job
from outwall.schemas import TailorGapAnswerRecord
from outwall.scoring.base import ScoringDossierInput

_MAX_JD_PROMPT_CHARS = 7000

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
    "8. Keep skill_groups compact (3-4 categories) and target a crisp, balanced 1-page US Letter "
    "layout (2-3 line summary, 4-6 strong bullets for the most recent role, 2-3 distinct bullets "
    "for earlier roles) so Summary, Technical Skills, Experience, Education, and Publications fit."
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


def build_tailored_resume_prompt(
    *,
    job: Job,
    company_name: str,
    dossier: ScoringDossierInput,
    answers: list[TailorGapAnswerRecord],
    resume_angle: str | None = None,
) -> str:
    """Assemble sanitized Dossier, gap confirmations, and job payload for resume drafting."""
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

    gap_guidance = {
        "confirmed_for_resume": confirmed,
        "adjacent_for_interview_prep_only_do_not_put_on_resume": adjacent_prep_only,
        "excluded_non_experience_do_not_claim": excluded_none,
    }

    return (
        "Sanitized Candidate Dossier (no personal contact PII):\n"
        f"{json.dumps(_serialize_dossier(dossier), ensure_ascii=False)}\n\n"
        "User Gap Check Confirmations:\n"
        f"{json.dumps(gap_guidance, ensure_ascii=False)}\n\n"
        "Target Job Posting:\n"
        f"{json.dumps(_serialize_job(job, company_name, resume_angle), ensure_ascii=False)}"
    )
