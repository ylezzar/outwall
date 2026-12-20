"""Candidate Dossier persistence and PII-stripping runtime YAML importer."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import yaml
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.models import Dossier
from outwall.schemas import (
    CandidateHeaderInput,
    DossierAppendRequest,
    DossierResponse,
    DossierUpsertRequest,
    EducationEntry,
    ExperienceHighlight,
    NonExperienceGuardrail,
    RoleArchetype,
    SkillCategory,
    VerifiedFact,
    WorkAuthorization,
)
from outwall.services.experience import compute_effective_yoe

_PII_KEYS = frozenset(
    {
        "email",
        "emails",
        "phone",
        "phone_number",
        "mobile",
        "telephone",
        "address",
        "street",
        "street_address",
        "home_address",
        "postal_code",
        "zip",
        "zip_code",
        "ssn",
        "sin",
        "dob",
        "date_of_birth",
        "birthdate",
        "contact",
        "contact_info",
        "personal_info",
        "personal_details",
    }
)


def strip_pii(data: Any) -> Any:
    """Recursively remove personal contact and identity PII keys from parsed mappings."""
    if isinstance(data, dict):
        cleaned: dict[str, Any] = {}
        for key, value in data.items():
            key_norm = str(key).strip().lower()
            if key_norm in _PII_KEYS:
                continue
            cleaned[str(key)] = strip_pii(value)
        return cleaned
    if isinstance(data, list):
        return [strip_pii(item) for item in data]
    return data


def _split_commas_outside_brackets(text: str) -> list[str]:
    """Split on commas only at parenthesis/bracket depth zero."""
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    for char in text:
        if char in "([":
            depth += 1
            current.append(char)
        elif char in ")]":
            if depth > 0:
                depth -= 1
            current.append(char)
        elif char == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return parts


def _flatten_strings(value: Any) -> list[str]:
    """Flatten nested lists/mappings of skills or tags into deduplicated strings."""
    collected: list[str] = []
    if isinstance(value, str):
        for part in _split_commas_outside_brackets(value):
            item = part.strip()
            if item:
                collected.append(item)
    elif isinstance(value, list | tuple | set):
        for elem in value:
            collected.extend(_flatten_strings(elem))
    elif isinstance(value, dict):
        for elem in value.values():
            collected.extend(_flatten_strings(elem))

    seen: set[str] = set()
    deduped: list[str] = []
    for item in collected:
        lowered = item.lower()
        if lowered not in seen:
            seen.add(lowered)
            deduped.append(item)
    return deduped


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    """Strip and deduplicate prose strings without splitting on commas."""
    seen: set[str] = set()
    deduped: list[str] = []
    for item in items:
        cleaned = str(item).strip()
        if not cleaned:
            continue
        lowered = cleaned.lower()
        if lowered not in seen:
            seen.add(lowered)
            deduped.append(cleaned)
    return deduped


_BULLET_META_KEYS = frozenset(
    {"id", "tags", "facts", "metrics", "keywords", "category", "archetype"}
)


def _parse_experience_bullets(
    raw_bullets: Any,
) -> tuple[list[str], list[str], list[VerifiedFact]]:
    """Extract 1 clean bullet per YAML item, tags, and verified experience facts."""
    if raw_bullets is None:
        return [], [], []
    if isinstance(raw_bullets, str):
        text = raw_bullets.strip()
        return ([text] if text else []), [], []
    if not isinstance(raw_bullets, list):
        return [], [], []

    bullets: list[str] = []
    tags: list[str] = []
    verified_facts: list[VerifiedFact] = []
    for elem in raw_bullets:
        if isinstance(elem, str):
            cleaned = elem.strip()
            if cleaned:
                bullets.append(cleaned)
            continue
        if not isinstance(elem, dict):
            continue

        elem_tags = _flatten_strings(elem.get("tags") or [])
        if elem_tags:
            tags.extend(elem_tags)

        primary: str | None = None
        for key in ("text", "bullet", "statement", "summary"):
            val = elem.get(key)
            if isinstance(val, str) and val.strip():
                primary = val.strip()
                break

        if primary is None:
            for key, val in elem.items():
                if str(key).strip().lower() in _BULLET_META_KEYS:
                    continue
                if isinstance(val, str) and val.strip():
                    primary = val.strip()
                    break

        raw_facts = elem.get("facts")
        if isinstance(raw_facts, str):
            raw_facts_list: list[Any] = [raw_facts]
        elif isinstance(raw_facts, list):
            raw_facts_list = raw_facts
        else:
            raw_facts_list = []

        elem_facts: list[str] = []
        for fact in raw_facts_list:
            if not isinstance(fact, str):
                continue
            cleaned_fact = fact.strip()
            if cleaned_fact:
                elem_facts.append(cleaned_fact)
                verified_facts.append(
                    VerifiedFact(
                        category="experience_fact",
                        statement=_cap(cleaned_fact, 2000),
                        tags=elem_tags,
                        source="yaml",
                    )
                )

        if primary:
            bullets.append(primary)
        elif elem_facts:
            bullets.append(elem_facts[0])

    return _dedupe_preserve_order(bullets), _flatten_strings(tags), verified_facts


def _explicit_bool(raw: dict[str, Any], key: str) -> bool | None:
    """Return an explicit boolean flag from a mapping, or None when absent."""
    if key not in raw or raw[key] is None:
        return None
    return bool(raw[key])


def _parse_work_authorization(raw: Any) -> WorkAuthorization:
    if isinstance(raw, str):
        text = raw.strip()
        lowered = text.lower()
        canadian_citizen = "canadian citizen" in lowered
        canada_auth = canadian_citizen or "authorized to work in canada" in lowered
        us_auth = "tn visa" in lowered or "authorized to work in the us" in lowered
        return WorkAuthorization(
            canadian_citizen=canadian_citizen,
            canada_work_authorized=canada_auth,
            us_work_authorized=us_auth,
            notes=text or None,
        )
    if not isinstance(raw, dict):
        return WorkAuthorization()

    citizenships = {str(c).strip().lower() for c in (raw.get("citizenships") or []) if c}
    authorized_countries = {
        str(c).strip().lower() for c in (raw.get("authorized_countries") or []) if c
    }
    clearances = [
        str(c).strip()
        for c in (raw.get("security_clearances") or raw.get("clearances") or [])
        if str(c).strip()
    ]

    raw_us_citizen = _explicit_bool(raw, "us_citizen")
    us_citizen = (
        raw_us_citizen
        if raw_us_citizen is not None
        else bool({"us", "usa", "united states"} & citizenships)
    )
    raw_canadian_citizen = _explicit_bool(raw, "canadian_citizen")
    canadian_citizen = (
        raw_canadian_citizen
        if raw_canadian_citizen is not None
        else bool({"ca", "can", "canada"} & citizenships)
    )
    raw_us_work_authorized = _explicit_bool(raw, "us_work_authorized")
    us_work_authorized = (
        raw_us_work_authorized
        if raw_us_work_authorized is not None
        else us_citizen or bool({"us", "usa", "united states"} & authorized_countries)
    )
    raw_canada_work_authorized = _explicit_bool(raw, "canada_work_authorized")
    canada_work_authorized = (
        raw_canada_work_authorized
        if raw_canada_work_authorized is not None
        else canadian_citizen or bool({"ca", "can", "canada"} & authorized_countries)
    )
    raw_has_clearance = _explicit_bool(raw, "has_security_clearance")
    has_clearance = (
        raw_has_clearance if raw_has_clearance is not None else bool(clearances)
    )
    raw_itar_eligible = _explicit_bool(raw, "itar_eligible")
    itar_eligible = raw_itar_eligible if raw_itar_eligible is not None else us_citizen

    return WorkAuthorization(
        us_citizen=us_citizen,
        canadian_citizen=canadian_citizen,
        us_work_authorized=us_work_authorized,
        canada_work_authorized=canada_work_authorized,
        requires_sponsorship=bool(raw.get("requires_sponsorship", False)),
        has_security_clearance=has_clearance,
        security_clearances=clearances,
        itar_eligible=itar_eligible,
        notes=str(raw["notes"]).strip() if raw.get("notes") else None,
    )


def _cap(text: str, limit: int) -> str:
    """Trim whitespace and cap overly long YAML labels to schema bounds."""
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    return f"{cleaned[: limit - 1].rstrip()}…"


def _parse_archetypes(raw: Any) -> list[RoleArchetype]:
    if not raw:
        return []
    items: list[RoleArchetype] = []
    if isinstance(raw, dict):
        entries = [
            {"name": k, **(v if isinstance(v, dict) else {"description": v})}
            for k, v in raw.items()
        ]
    elif isinstance(raw, list):
        entries = list(raw)
    else:
        return []

    for idx, entry in enumerate(entries):
        if isinstance(entry, str) and entry.strip():
            items.append(RoleArchetype(name=_cap(entry, 255), priority=(idx + 1) * 10))
        elif isinstance(entry, dict):
            name = str(
                entry.get("label")
                or entry.get("name")
                or entry.get("title")
                or entry.get("role")
                or ""
            ).strip()
            if not name:
                continue
            desc_raw = entry.get("description") or entry.get("summary_template")
            items.append(
                RoleArchetype(
                    name=_cap(name, 255),
                    description=str(desc_raw).strip() if desc_raw else None,
                    target_titles=_flatten_strings(
                        entry.get("target_titles") or entry.get("titles") or []
                    ),
                    key_strengths=_flatten_strings(
                        entry.get("key_strengths")
                        or entry.get("strengths")
                        or entry.get("priority_skills")
                        or []
                    ),
                    priority=int(entry.get("priority", (idx + 1) * 10)),
                )
            )
    return items


def _parse_guardrails(raw: Any) -> list[NonExperienceGuardrail]:
    if not raw:
        return []
    if isinstance(raw, dict):
        entries: list[Any] = [
            {"skill": k, **(v if isinstance(v, dict) else {"reason": str(v)})}
            for k, v in raw.items()
        ]
    elif isinstance(raw, list):
        entries = list(raw)
    else:
        return []

    guardrails: list[NonExperienceGuardrail] = []
    for entry in entries:
        if isinstance(entry, str) and entry.strip():
            raw_text = entry.strip()
            guardrails.append(
                NonExperienceGuardrail(
                    skill=_cap(raw_text, 2000),
                    reason=raw_text if len(raw_text) > 2000 else None,
                )
            )
        elif isinstance(entry, dict):
            raw_skill = str(
                entry.get("skill")
                or entry.get("term")
                or entry.get("name")
                or entry.get("rule")
                or entry.get("statement")
                or entry.get("text")
                or ""
            ).strip()
            if not raw_skill:
                continue
            keywords = _flatten_strings(entry.get("keywords") or entry.get("aliases") or [])
            reason = str(entry["reason"]).strip() if entry.get("reason") else None
            if len(raw_skill) > 2000 and not reason:
                reason = raw_skill
            require_mandatory = bool(entry.get("require_mandatory_context", True))
            do_not_claim = bool(entry.get("do_not_claim", True))
            do_not_ask_again = bool(entry.get("do_not_ask_again", True))
            guardrails.append(
                NonExperienceGuardrail(
                    skill=_cap(raw_skill, 2000),
                    keywords=keywords,
                    reason=reason,
                    require_mandatory_context=require_mandatory,
                    do_not_claim=do_not_claim,
                    do_not_ask_again=do_not_ask_again,
                )
            )
    return guardrails


def _parse_categorized_skills(raw: Any) -> list[SkillCategory]:
    if not raw:
        return []
    categories: list[SkillCategory] = []
    if isinstance(raw, dict):
        for cat_name, cat_items in raw.items():
            name = _cap(str(cat_name), 128)
            items = _flatten_strings(cat_items)
            if name and items:
                categories.append(SkillCategory(category=name, items=items))
        return categories

    if isinstance(raw, list):
        if all(isinstance(elem, dict) for elem in raw):
            for entry in raw:
                cat = _cap(str(entry.get("category") or entry.get("name") or ""), 128)
                items = _flatten_strings(entry.get("items") or entry.get("skills") or [])
                if cat and items:
                    categories.append(SkillCategory(category=cat, items=items))
            return categories
        flat = _flatten_strings(raw)
        if flat:
            return [SkillCategory(category="general", items=flat)]
    return []


def _sync_verified_skills(
    skills: list[SkillCategory],
    explicit_verified: list[str],
) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for item in [*explicit_verified, *(s for cat in skills for s in cat.items)]:
        cleaned = item.strip()
        if not cleaned:
            continue
        lowered = cleaned.lower()
        if lowered not in seen:
            seen.add(lowered)
            merged.append(cleaned)
    return merged


def _parse_verified_facts(raw: Any) -> list[VerifiedFact]:
    if not raw:
        return []
    if isinstance(raw, dict):
        entries: list[Any] = []
        for cat_name, val in raw.items():
            if isinstance(val, list):
                for elem in val:
                    if isinstance(elem, str):
                        entries.append({"category": cat_name, "statement": elem})
                    elif isinstance(elem, dict):
                        entries.append({"category": cat_name, **elem})
            elif isinstance(val, str):
                entries.append({"category": cat_name, "statement": val})
    elif isinstance(raw, list):
        entries = list(raw)
    else:
        return []

    facts: list[VerifiedFact] = []
    for entry in entries:
        if isinstance(entry, str) and entry.strip():
            facts.append(VerifiedFact(statement=_cap(entry, 2000)))
        elif isinstance(entry, dict):
            stmt = str(
                entry.get("statement")
                or entry.get("text")
                or entry.get("fact")
                or entry.get("bullet")
                or ""
            ).strip()
            if not stmt:
                continue
            facts.append(
                VerifiedFact(
                    category=_cap(str(entry.get("category") or "general"), 128) or "general",
                    statement=_cap(stmt, 2000),
                    tags=_flatten_strings(entry.get("tags") or []),
                    source=_cap(str(entry.get("source") or "yaml"), 64) or "yaml",
                )
            )
    return facts


def _parse_experience_highlights_with_facts(
    raw: Any,
) -> tuple[list[ExperienceHighlight], list[VerifiedFact]]:
    if not isinstance(raw, list):
        return [], []
    items: list[ExperienceHighlight] = []
    all_facts: list[VerifiedFact] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue

        title_variants: dict[str, str] = {}
        raw_variants = entry.get("title_variants")
        if isinstance(raw_variants, dict):
            for tk, tv in raw_variants.items():
                key = str(tk).strip()
                if key and isinstance(tv, str) and tv.strip():
                    title_variants[key] = tv.strip()
        for k, v in entry.items():
            key_str = str(k).strip()
            if key_str.startswith("title_") and isinstance(v, str) and v.strip():
                variant_key = key_str.removeprefix("title_").strip()
                if variant_key:
                    title_variants[variant_key] = v.strip()
        if isinstance(entry.get("titles"), dict):
            for tk, tv in entry["titles"].items():
                if isinstance(tv, str) and tv.strip():
                    title_variants[str(tk).strip()] = tv.strip()

        role = str(
            entry.get("role")
            or entry.get("title")
            or entry.get("name")
            or next(iter(title_variants.values()), "")
        ).strip()
        if not role:
            continue

        org_raw = entry.get("organization") or entry.get("company")
        location_raw = entry.get("location")
        period_raw = entry.get("period") or entry.get("dates")
        parsed_bullets, bullet_tags, bullet_facts = _parse_experience_bullets(
            entry.get("highlights")
            or entry.get("bullets")
            or entry.get("achievements")
            or []
        )
        all_facts.extend(bullet_facts)
        explicit_tech = _flatten_strings(
            entry.get("technologies") or entry.get("tech") or entry.get("skills") or []
        )
        combined_tech = _flatten_strings([*explicit_tech, *bullet_tags])

        items.append(
            ExperienceHighlight(
                organization=str(org_raw).strip() if org_raw else None,
                role=_cap(role, 255),
                location=_cap(str(location_raw), 128) if location_raw else None,
                period=str(period_raw).strip() if period_raw else None,
                title_variants=title_variants,
                highlights=parsed_bullets,
                technologies=combined_tech,
            )
        )
    return items, all_facts


def _parse_experience_highlights(raw: Any) -> list[ExperienceHighlight]:
    items, _facts = _parse_experience_highlights_with_facts(raw)
    return items


def _parse_education(raw: Any) -> list[EducationEntry]:
    if not isinstance(raw, list):
        return []
    items: list[EducationEntry] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        degree = str(entry.get("degree") or "").strip()
        institution = str(
            entry.get("institution") or entry.get("school") or entry.get("university") or ""
        ).strip()
        if not degree or not institution:
            continue
        location_raw = entry.get("location")
        period_raw = entry.get("period") or entry.get("dates")
        note_raw = entry.get("note")
        if not note_raw:
            thesis_raw = entry.get("thesis") or entry.get("thesis_l1")
            if isinstance(thesis_raw, str) and thesis_raw.strip():
                t_clean = thesis_raw.strip()
                if t_clean.lower().startswith("thesis:"):
                    note_raw = t_clean
                else:
                    note_raw = f"Thesis: {t_clean}"
        items.append(
            EducationEntry(
                degree=_cap(degree, 255),
                institution=_cap(institution, 255),
                location=_cap(str(location_raw), 128) if location_raw else None,
                period=_cap(str(period_raw), 128) if period_raw else None,
                note=_cap(str(note_raw), 500) if note_raw else None,
            )
        )
    return items


def _parse_publications(raw: Any) -> list[str]:
    if not raw:
        return []
    entries = [raw] if isinstance(raw, str | dict) else (list(raw) if isinstance(raw, list) else [])
    results: list[str] = []
    for entry in entries:
        if isinstance(entry, str):
            cleaned = entry.strip()
            if cleaned:
                results.append(cleaned)
        elif isinstance(entry, dict):
            base = str(entry.get("citation") or entry.get("title") or "").strip()
            if not base:
                continue
            venue = str(entry.get("venue") or "").strip()
            year = str(entry.get("year") or "").strip()
            parts = [base]
            if venue and venue.lower() not in base.lower():
                parts.append(venue)
            if year and year not in base:
                parts.append(year)
            results.append(", ".join(parts))
    return _dedupe_preserve_order(results)


def extract_candidate_header_from_yaml(yaml_content: str) -> CandidateHeaderInput | None:
    """Extract local-only contact header fields from YAML before PII stripping."""
    try:
        loaded = yaml.safe_load(yaml_content)
    except yaml.YAMLError:
        return None
    if not isinstance(loaded, dict):
        return None

    containers: list[dict[str, Any]] = []
    for key in ("contact", "contact_info", "personal_info", "candidate", "profile"):
        val = loaded.get(key)
        if isinstance(val, dict):
            containers.append(val)
    containers.append(loaded)

    def _pick(*keys: str) -> str | None:
        for container in containers:
            for k in keys:
                val = container.get(k)
                if isinstance(val, str) and val.strip():
                    return val.strip()
        return None

    header = CandidateHeaderInput(
        full_name=_pick("full_name", "name"),
        email=_pick("email"),
        phone=_pick("phone", "phone_number", "mobile", "telephone"),
        location=_pick("location", "address"),
        linkedin=_pick("linkedin", "linkedin_url"),
        github=_pick("github", "github_url"),
        website=_pick("website", "url", "portfolio"),
    )
    if any(
        getattr(header, field)
        for field in ("full_name", "email", "phone", "location", "linkedin", "github", "website")
    ):
        return header
    return None


def _extract_contact_work_authorization(loaded: dict[str, Any]) -> Any:
    for key in ("contact", "contact_info", "personal_info"):
        container = loaded.get(key)
        if isinstance(container, dict):
            for auth_key in ("work_authorization", "work_authorization_long", "authorization"):
                val = container.get(auth_key)
                if val:
                    return val
    return None


def parse_experience_yaml(yaml_content: str) -> DossierUpsertRequest:
    """Safely parse a runtime experience YAML string into a sanitized Dossier payload."""
    try:
        loaded = yaml.safe_load(yaml_content)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML syntax: {exc}") from exc

    if not isinstance(loaded, dict):
        raise ValueError("Experience YAML must parse to a top-level mapping/object.")

    contact_work_auth = _extract_contact_work_authorization(loaded)
    sanitized: dict[str, Any] = strip_pii(loaded)
    if not sanitized and not contact_work_auth:
        raise ValueError("Experience YAML contained no importable fields after sanitization.")

    nested_profile: dict[str, Any] = {}
    for container_key in ("candidate", "profile"):
        container = sanitized.get(container_key)
        if isinstance(container, dict):
            nested_profile = container
            break

    headline_raw = (
        sanitized.get("headline")
        or sanitized.get("title")
        or sanitized.get("target_title")
        or nested_profile.get("headline")
        or nested_profile.get("title")
    )
    raw_profile_val = sanitized.get("profile")
    summary_raw = (
        sanitized.get("summary")
        or sanitized.get("positioning")
        or nested_profile.get("summary")
        or nested_profile.get("positioning")
        or (raw_profile_val if isinstance(raw_profile_val, str) else None)
    )
    work_auth_raw = (
        sanitized.get("work_authorization")
        or sanitized.get("authorization")
        or sanitized.get("eligibility")
        or nested_profile.get("work_authorization")
        or nested_profile.get("authorization")
        or nested_profile.get("eligibility")
        or contact_work_auth
    )
    archetypes_raw = (
        sanitized.get("role_archetypes")
        or sanitized.get("archetypes")
        or sanitized.get("target_roles")
    )
    experience_raw = (
        sanitized.get("experience_highlights")
        or sanitized.get("experience")
        or sanitized.get("work_experience")
        or sanitized.get("employment")
        or sanitized.get("roles")
        or sanitized.get("projects")
    )
    guardrails_raw = (
        sanitized.get("non_experience_guardrails")
        or sanitized.get("guardrails")
        or sanitized.get("non_experience")
        or sanitized.get("non_experience_skills")
        or sanitized.get("exclusions")
        or sanitized.get("do_not_claim")
    )

    facts_raw = (
        sanitized.get("verified_facts")
        or sanitized.get("facts")
        or sanitized.get("verified_bullets")
    )
    education_raw = sanitized.get("education")
    publications_raw = sanitized.get("publications")
    headline_key_present = any(
        key in sanitized or key in nested_profile
        for key in ("headline", "title", "target_title")
    )
    summary_key_present = (
        any(key in sanitized or key in nested_profile for key in ("summary", "positioning"))
        or isinstance(raw_profile_val, str)
    )
    parsed_archetypes = _parse_archetypes(archetypes_raw)
    if not headline_raw and not headline_key_present and parsed_archetypes:
        headline_raw = parsed_archetypes[0].name
    if (
        not summary_raw
        and not summary_key_present
        and parsed_archetypes
        and parsed_archetypes[0].description
    ):
        summary_raw = parsed_archetypes[0].description

    categorized_skills = _parse_categorized_skills(sanitized.get("skills"))
    if not categorized_skills:
        fallback_skills_raw = (
            sanitized.get("verified_skills")
            or sanitized.get("technical_skills")
            or sanitized.get("core_skills")
        )
        categorized_skills = _parse_categorized_skills(fallback_skills_raw)
    explicit_flat = _flatten_strings(sanitized.get("verified_skills"))
    synced_verified = _sync_verified_skills(categorized_skills, explicit_flat)

    parsed_experience, exp_facts = _parse_experience_highlights_with_facts(experience_raw)
    merged_facts: list[VerifiedFact] = []
    seen_facts: set[str] = set()
    for fact in [*_parse_verified_facts(facts_raw), *exp_facts]:
        norm_stmt = fact.statement.strip().lower()
        if norm_stmt and norm_stmt not in seen_facts:
            seen_facts.add(norm_stmt)
            merged_facts.append(fact)

    yoe_kwargs: dict[str, Any] = {}
    yoe_raw: Any = None
    yoe_present = False
    for container in (sanitized, nested_profile):
        for key in ("years_of_experience", "yoe"):
            if key in container:
                yoe_raw = container[key]
                yoe_present = True
                break
        if yoe_present:
            break
    if yoe_present:
        if yoe_raw is None or (isinstance(yoe_raw, str) and not yoe_raw.strip()):
            yoe_kwargs["years_of_experience"] = None
        elif isinstance(yoe_raw, bool):
            raise ValueError("years_of_experience must be a number between 0 and 60.")
        else:
            try:
                yoe_kwargs["years_of_experience"] = float(yoe_raw)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "years_of_experience must be a number between 0 and 60."
                ) from exc

    for key in ("yoe_green_max_overage", "yoe_amber_max_overage"):
        raw_val: Any = None
        found = False
        for container in (sanitized, nested_profile):
            if key in container:
                raw_val = container[key]
                found = True
                break
        if found and raw_val is not None:
            if isinstance(raw_val, bool):
                raise ValueError(f"{key} must be a non-negative integer.")
            try:
                if isinstance(raw_val, float) and not raw_val.is_integer():
                    raise ValueError(f"{key} must be an integer.")
                yoe_kwargs[key] = int(raw_val)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{key} must be a non-negative integer.") from exc

    try:
        return DossierUpsertRequest(
            headline=_cap(str(headline_raw), 255) if headline_raw else None,
            summary=str(summary_raw).strip() if summary_raw else None,
            work_authorization=_parse_work_authorization(work_auth_raw),
            role_archetypes=parsed_archetypes,
            skills=categorized_skills,
            verified_skills=synced_verified,
            experience_highlights=parsed_experience,
            verified_facts=merged_facts,
            education=_parse_education(education_raw),
            publications=_parse_publications(publications_raw),
            non_experience_guardrails=_parse_guardrails(guardrails_raw),
            **yoe_kwargs,
        )
    except ValidationError as exc:
        raise ValueError(str(exc)) from exc


def get_dossier(session: Session, user_id: str) -> Dossier | None:
    """Return the active user's Dossier or None."""
    return session.scalar(select(Dossier).where(Dossier.user_id == user_id))


def upsert_dossier(
    session: Session,
    user_id: str,
    payload: DossierUpsertRequest,
    *,
    source_format: str = "json",
) -> Dossier:
    """Create or update the user's single Dossier row idempotently."""
    now = datetime.now(UTC)
    synced_skills = _sync_verified_skills(payload.skills, payload.verified_skills)
    skills_dump = [cat.model_dump(mode="json") for cat in payload.skills]
    facts_dump = [fact.model_dump(mode="json") for fact in payload.verified_facts]
    education_dump = [edu.model_dump(mode="json") for edu in payload.education]
    publications_dump = _dedupe_preserve_order(payload.publications)
    guardrails_dump = [g.model_dump(mode="json") for g in payload.non_experience_guardrails]

    dossier = get_dossier(session, user_id)
    if dossier is None:
        dossier = Dossier(
            user_id=user_id,
            headline=payload.headline,
            summary=payload.summary,
            work_authorization_json=payload.work_authorization.model_dump(mode="json"),
            role_archetypes_json=[
                item.model_dump(mode="json") for item in payload.role_archetypes
            ],
            skills_json=skills_dump,
            verified_skills_json=synced_skills,
            experience_highlights_json=[
                item.model_dump(mode="json") for item in payload.experience_highlights
            ],
            verified_facts_json=facts_dump,
            education_json=education_dump,
            publications_json=publications_dump,
            non_experience_guardrails_json=guardrails_dump,
            years_of_experience=payload.years_of_experience,
            yoe_green_max_overage=payload.yoe_green_max_overage,
            yoe_amber_max_overage=payload.yoe_amber_max_overage,
            source_format=source_format,
            created_at=now,
            updated_at=now,
        )
        session.add(dossier)
    else:
        dossier.headline = payload.headline
        dossier.summary = payload.summary
        dossier.work_authorization_json = payload.work_authorization.model_dump(mode="json")
        dossier.role_archetypes_json = [
            item.model_dump(mode="json") for item in payload.role_archetypes
        ]
        dossier.skills_json = skills_dump
        dossier.verified_skills_json = synced_skills
        dossier.experience_highlights_json = [
            item.model_dump(mode="json") for item in payload.experience_highlights
        ]
        dossier.verified_facts_json = facts_dump
        if "education" in payload.model_fields_set:
            dossier.education_json = education_dump
        if "publications" in payload.model_fields_set:
            dossier.publications_json = publications_dump
        dossier.non_experience_guardrails_json = guardrails_dump
        if source_format == "yaml":
            new_green = (
                payload.yoe_green_max_overage
                if "yoe_green_max_overage" in payload.model_fields_set
                else dossier.yoe_green_max_overage
            )
            new_amber = (
                payload.yoe_amber_max_overage
                if "yoe_amber_max_overage" in payload.model_fields_set
                else dossier.yoe_amber_max_overage
            )
            if new_amber < new_green:
                raise ValueError(
                    "yoe_amber_max_overage must be greater than or equal to yoe_green_max_overage."
                )
            dossier.years_of_experience = (
                payload.years_of_experience
                if "years_of_experience" in payload.model_fields_set
                else None
            )
            dossier.yoe_green_max_overage = new_green
            dossier.yoe_amber_max_overage = new_amber
        else:
            dossier.years_of_experience = payload.years_of_experience
            dossier.yoe_green_max_overage = payload.yoe_green_max_overage
            dossier.yoe_amber_max_overage = payload.yoe_amber_max_overage
        dossier.source_format = source_format
        dossier.updated_at = now

    session.commit()
    session.refresh(dossier)
    return dossier


def append_to_dossier(
    session: Session,
    user_id: str,
    payload: DossierAppendRequest,
) -> Dossier:
    """Incrementally append skills, guardrails, verified facts, or experience bullets."""
    now = datetime.now(UTC)
    dossier = get_dossier(session, user_id)
    if dossier is None:
        dossier = upsert_dossier(session, user_id, DossierUpsertRequest(), source_format="json")

    existing_skills = [
        SkillCategory.model_validate(item) for item in (dossier.skills_json or [])
    ]
    cat_index = {cat.category.strip().lower(): cat for cat in existing_skills}
    for incoming_cat in payload.skills:
        key = incoming_cat.category.strip().lower()
        clean_items = _flatten_strings(incoming_cat.items)
        if key in cat_index:
            cat_index[key].items = _flatten_strings([*cat_index[key].items, *clean_items])
        elif clean_items:
            new_cat = SkillCategory(category=incoming_cat.category.strip(), items=clean_items)
            existing_skills.append(new_cat)
            cat_index[key] = new_cat

    existing_guardrails = [
        NonExperienceGuardrail.model_validate(item)
        for item in (dossier.non_experience_guardrails_json or [])
    ]
    guardrail_index = {g.skill.strip().lower(): g for g in existing_guardrails}
    for incoming_g in payload.non_experience_guardrails:
        key = incoming_g.skill.strip().lower()
        if key in guardrail_index:
            target_g = guardrail_index[key]
            target_g.keywords = _flatten_strings([*target_g.keywords, *incoming_g.keywords])
            if incoming_g.reason:
                target_g.reason = incoming_g.reason
            target_g.do_not_claim = target_g.do_not_claim or incoming_g.do_not_claim
            target_g.do_not_ask_again = (
                target_g.do_not_ask_again or incoming_g.do_not_ask_again
            )
        else:
            new_g = incoming_g.model_copy(
                update={"added_at": incoming_g.added_at or now}
            )
            existing_guardrails.append(new_g)
            guardrail_index[key] = new_g

    existing_facts = [
        VerifiedFact.model_validate(item) for item in (dossier.verified_facts_json or [])
    ]
    fact_seen = {fact.statement.strip().lower() for fact in existing_facts}
    for incoming_fact in payload.verified_facts:
        norm_stmt = incoming_fact.statement.strip().lower()
        if norm_stmt not in fact_seen:
            fact_seen.add(norm_stmt)
            existing_facts.append(incoming_fact)

    existing_highlights = [
        ExperienceHighlight.model_validate(item)
        for item in (dossier.experience_highlights_json or [])
    ]
    highlight_index = {
        ((h.organization or "").strip().lower(), h.role.strip().lower()): h
        for h in existing_highlights
    }
    for incoming_h in payload.experience_highlights:
        h_key = ((incoming_h.organization or "").strip().lower(), incoming_h.role.strip().lower())
        if h_key in highlight_index:
            target_h = highlight_index[h_key]
            target_h.highlights = _dedupe_preserve_order(
                [*target_h.highlights, *incoming_h.highlights]
            )
            target_h.technologies = _flatten_strings(
                [*target_h.technologies, *incoming_h.technologies]
            )
            if incoming_h.location and not target_h.location:
                target_h.location = incoming_h.location
            if incoming_h.period and not target_h.period:
                target_h.period = incoming_h.period
        else:
            existing_highlights.append(incoming_h)
            highlight_index[h_key] = incoming_h

    dossier.skills_json = [cat.model_dump(mode="json") for cat in existing_skills]
    dossier.verified_skills_json = _sync_verified_skills(
        existing_skills, list(dossier.verified_skills_json or [])
    )
    dossier.non_experience_guardrails_json = [
        g.model_dump(mode="json") for g in existing_guardrails
    ]
    dossier.verified_facts_json = [fact.model_dump(mode="json") for fact in existing_facts]
    dossier.experience_highlights_json = [
        h.model_dump(mode="json") for h in existing_highlights
    ]
    dossier.updated_at = now

    session.commit()
    session.refresh(dossier)
    return dossier


def import_dossier_yaml(session: Session, user_id: str, yaml_content: str) -> Dossier:
    """Parse runtime YAML experience data, strip PII, and persist the user's Dossier."""
    payload = parse_experience_yaml(yaml_content)
    return upsert_dossier(session, user_id, payload, source_format="yaml")


def dossier_to_response(dossier: Dossier) -> DossierResponse:
    """Convert a Dossier ORM model into its public API schema."""
    highlights = [
        ExperienceHighlight.model_validate(item)
        for item in (dossier.experience_highlights_json or [])
    ]
    return DossierResponse(
        id=dossier.id,
        user_id=dossier.user_id,
        headline=dossier.headline,
        summary=dossier.summary,
        work_authorization=WorkAuthorization.model_validate(
            dossier.work_authorization_json or {}
        ),
        role_archetypes=[
            RoleArchetype.model_validate(item) for item in (dossier.role_archetypes_json or [])
        ],
        skills=[
            SkillCategory.model_validate(item) for item in (dossier.skills_json or [])
        ],
        verified_skills=list(dossier.verified_skills_json or []),
        experience_highlights=highlights,
        verified_facts=[
            VerifiedFact.model_validate(item) for item in (dossier.verified_facts_json or [])
        ],
        education=[
            EducationEntry.model_validate(item) for item in (dossier.education_json or [])
        ],
        publications=[
            str(pub).strip()
            for pub in (dossier.publications_json or [])
            if str(pub).strip()
        ],
        non_experience_guardrails=[
            NonExperienceGuardrail.model_validate(item)
            for item in (dossier.non_experience_guardrails_json or [])
        ],
        years_of_experience=dossier.years_of_experience,
        yoe_green_max_overage=dossier.yoe_green_max_overage,
        yoe_amber_max_overage=dossier.yoe_amber_max_overage,
        effective_years_of_experience=compute_effective_yoe(
            dossier.years_of_experience, highlights
        ),
        source_format=dossier.source_format,
        created_at=dossier.created_at,
        updated_at=dossier.updated_at,
    )


def export_dossier_yaml(dossier: Dossier) -> str:
    """Serialize a Dossier to deterministic, import-compatible master_experience.yaml content."""
    response = dossier_to_response(dossier)
    work_auth = response.work_authorization
    payload: dict[str, Any] = {
        "headline": response.headline,
        "summary": response.summary,
        "work_authorization": {
            "us_citizen": work_auth.us_citizen,
            "canadian_citizen": work_auth.canadian_citizen,
            "us_work_authorized": work_auth.us_work_authorized,
            "canada_work_authorized": work_auth.canada_work_authorized,
            "requires_sponsorship": work_auth.requires_sponsorship,
            "has_security_clearance": work_auth.has_security_clearance,
            "security_clearances": list(work_auth.security_clearances),
            "itar_eligible": work_auth.itar_eligible,
            "notes": work_auth.notes,
        },
        "role_archetypes": [
            {
                "name": archetype.name,
                "description": archetype.description,
                "target_titles": list(archetype.target_titles),
                "key_strengths": list(archetype.key_strengths),
                "priority": archetype.priority,
            }
            for archetype in response.role_archetypes
        ],
        "skills": [
            {"category": category.category, "items": list(category.items)}
            for category in response.skills
        ],
        "experience_highlights": [
            {
                "organization": experience.organization,
                "role": experience.role,
                "location": experience.location,
                "period": experience.period,
                "title_variants": dict(experience.title_variants),
                "highlights": list(experience.highlights),
                "technologies": list(experience.technologies),
            }
            for experience in response.experience_highlights
        ],
        "verified_facts": [
            {
                "category": fact.category,
                "statement": fact.statement,
                "tags": list(fact.tags),
                "source": fact.source,
            }
            for fact in response.verified_facts
        ],
        "education": [
            {
                "degree": entry.degree,
                "institution": entry.institution,
                "location": entry.location,
                "period": entry.period,
                "note": entry.note,
            }
            for entry in response.education
        ],
        "publications": list(response.publications),
        "non_experience_guardrails": [
            {
                "skill": guardrail.skill,
                "keywords": list(guardrail.keywords),
                "reason": guardrail.reason,
                "require_mandatory_context": guardrail.require_mandatory_context,
                "do_not_claim": guardrail.do_not_claim,
                "do_not_ask_again": guardrail.do_not_ask_again,
            }
            for guardrail in response.non_experience_guardrails
        ],
        "years_of_experience": response.years_of_experience,
        "yoe_green_max_overage": response.yoe_green_max_overage,
        "yoe_amber_max_overage": response.yoe_amber_max_overage,
    }
    return yaml.safe_dump(
        payload,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )
