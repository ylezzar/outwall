"""Prompt construction and JSON schema helpers for structured LLM Flare scoring."""

from __future__ import annotations

import json
from typing import Any

from outwall.scoring.base import ScoringDossierInput, ScoringJobInput

_MAX_JD_PROMPT_CHARS = 6000

SYSTEM_PROMPT = (
    "You are an expert technical career evaluator for Outwall. "
    "Evaluate each job posting strictly against the candidate's verified Dossier. "
    "Never invent experience the candidate does not possess, and flag every explicit "
    "dealbreaker (citizenship, security clearance, ITAR, mandatory non-experience skill, "
    "or compensation below floor). "
    "When the Dossier includes effective_years_of_experience, yoe_green_max_years, and "
    "yoe_amber_max_years, compare them against mandatory (non-preferred) experience "
    "requirements (using the lower bound for ranges and the matching degree-equivalency "
    "track for the candidate's education): assign at most 'amber' ('Stretch') when "
    "mandatory experience exceeds yoe_green_max_years up to yoe_amber_max_years, and "
    "assign 'red' ('Skip') when mandatory experience exceeds yoe_amber_max_years. "
    "Assign flare verdicts consistently: "
    "'green' (High landing odds / strong match), "
    "'amber' (Stretch / partial match worth review), "
    "'red' (Skip / dealbreaker or severe mismatch). "
    "Return valid JSON matching the provided schema for every job_id in the batch."
)


def chunk_response_json_schema(*, include_additional_properties: bool = True) -> dict[str, Any]:
    """Return an inline JSON Schema (no $defs/$ref) compatible with all LLM providers."""
    item_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "job_id": {"type": "string"},
            "score": {"type": "integer", "minimum": 0, "maximum": 100},
            "flare": {"type": "string", "enum": ["green", "amber", "red"]},
            "landing_odds": {"type": "string", "enum": ["High", "Stretch", "Skip"]},
            "best_archetype": {"type": "string"},
            "dealbreakers": {"type": "array", "items": {"type": "string"}},
            "why_fit": {"type": "string"},
            "main_gap": {"type": "string"},
            "resume_angle": {"type": "string"},
        },
        "required": [
            "job_id",
            "score",
            "flare",
            "landing_odds",
            "best_archetype",
            "dealbreakers",
            "why_fit",
            "main_gap",
            "resume_angle",
        ],
    }
    root_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "items": item_schema,
            }
        },
        "required": ["results"],
    }
    if include_additional_properties:
        item_schema["additionalProperties"] = False
        root_schema["additionalProperties"] = False
    return root_schema


def build_scoring_user_prompt(
    jobs: list[ScoringJobInput],
    dossier: ScoringDossierInput,
) -> str:
    """Serialize sanitized Dossier and job chunk payloads into a bounded user prompt."""
    dossier_payload = {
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
        "non_experience_guardrails": [
            g.model_dump(mode="json") for g in dossier.non_experience_guardrails
        ],
    }
    if dossier.education:
        dossier_payload["education"] = [e.model_dump(mode="json") for e in dossier.education]
    if dossier.effective_years_of_experience is not None:
        eff_yoe = dossier.effective_years_of_experience
        dossier_payload["effective_years_of_experience"] = eff_yoe
        dossier_payload["yoe_green_max_years"] = eff_yoe + dossier.yoe_green_max_overage
        dossier_payload["yoe_amber_max_years"] = eff_yoe + dossier.yoe_amber_max_overage

    jobs_payload = []
    for job in jobs:
        jd_text = (job.description_text or "").strip()
        if len(jd_text) > _MAX_JD_PROMPT_CHARS:
            jd_text = jd_text[:_MAX_JD_PROMPT_CHARS] + "\n...[truncated]"
        jobs_payload.append(
            {
                "job_id": job.job_id,
                "company_id": job.company_id,
                "title": job.title,
                "location": job.location_raw,
                "matched_territory": job.matched_territory,
                "min_base_floor": job.min_base_floor,
                "floor_currency": job.floor_currency,
                "salary_min": job.salary_min,
                "salary_max": job.salary_max,
                "salary_currency": job.salary_currency,
                "salary_status": job.salary_status,
                "pre_score": job.pre_score,
                "matched_keywords": job.matched_keywords,
                "description_text": jd_text,
            }
        )

    return (
        "Candidate Dossier:\n"
        f"{json.dumps(dossier_payload, ensure_ascii=False)}\n\n"
        "Evaluate EVERY job in the list below and return one item per job_id:\n"
        f"{json.dumps(jobs_payload, ensure_ascii=False)}"
    )
