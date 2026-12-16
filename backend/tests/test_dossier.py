"""Unit tests for user-scoped Dossier CRUD, YAML import, and PII stripping."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from outwall.models import Dossier, User
from outwall.schemas import (
    DossierAppendRequest,
    DossierUpsertRequest,
    ExperienceHighlight,
    NonExperienceGuardrail,
    RoleArchetype,
    SkillCategory,
    VerifiedFact,
    WorkAuthorization,
)
from outwall.seed import seed_defaults
from outwall.services.dossier import (
    append_to_dossier,
    dossier_to_response,
    get_dossier,
    import_dossier_yaml,
    parse_experience_yaml,
    upsert_dossier,
)


def test_dossier_upsert_idempotency_and_user_isolation(db_session: Session) -> None:
    seed_defaults(db_session)
    db_session.add(User(id="user-b", handle="user-b", display_name="User B"))
    db_session.commit()

    assert get_dossier(db_session, "local-default") is None

    first = upsert_dossier(
        db_session,
        "local-default",
        DossierUpsertRequest(
            headline="Staff Systems & Network Engineer",
            work_authorization=WorkAuthorization(
                canadian_citizen=True, canada_work_authorized=True
            ),
            role_archetypes=[RoleArchetype(name="Kernel Networking", priority=10)],
            verified_skills=["C++", "DPDK", "eBPF"],
            non_experience_guardrails=[NonExperienceGuardrail(skill="CUDA")],
        ),
    )
    assert first.headline == "Staff Systems & Network Engineer"
    assert first.non_experience_guardrails_json[0]["keywords"] == ["CUDA"]

    second = upsert_dossier(
        db_session,
        "local-default",
        DossierUpsertRequest(
            headline="Principal Platform Engineer",
            verified_skills=["C++", "eBPF", "Kubernetes"],
        ),
    )
    assert second.id == first.id
    assert second.headline == "Principal Platform Engineer"
    assert (
        db_session.scalar(
            select(func.count()).select_from(Dossier).where(Dossier.user_id == "local-default")
        )
        == 1
    )

    # User B remains isolated and sees no dossier from local-default
    assert get_dossier(db_session, "user-b") is None


def test_yaml_import_strips_pii_and_flattens_skills(db_session: Session) -> None:
    seed_defaults(db_session)

    yaml_text = """
personal_info:
  email: candidate@private.example
  phone: "+1-555-010-9999"
  address: "123 Secret St, Vancouver, BC"
  date_of_birth: "1990-01-01"
contact:
  phone_number: "555-1234"
ssn: "999-00-1234"
headline: "Principal Embedded & Networking Engineer"
summary: "10+ years in Linux kernel networking, C++20, and distributed telemetry."
work_authorization:
  citizenships: ["Canada"]
  authorized_countries: ["Canada", "United States"]
  us_citizen: false
  has_security_clearance: false
role_archetypes:
  - name: "Kernel & Data Plane"
    target_titles: ["Staff Network Engineer", "Kernel Engineer"]
    key_strengths: ["DPDK", "eBPF", "Linux"]
    priority: 1
  - "Distributed Telemetry Platform"
skills:
  languages: ["C++", "Python", "C"]
  networking: ["DPDK", "eBPF", "BGP", "C++"]
experience:
  - company: "Acme Silicon"
    role: "Staff Systems Engineer"
    period: "2022-2026"
    highlights:
      - "Led 100Gbps DPDK packet pipeline optimization"
      - email: "leak@private.example"
    technologies: ["C++", "DPDK", "Linux"]
non_experience_guardrails:
  - "CUDA kernel development"
  - skill: "Frontend React"
    keywords: ["React", "TypeScript"]
    reason: "No production frontend experience"
    require_mandatory_context: true
"""

    dossier = import_dossier_yaml(db_session, "local-default", yaml_text)
    resp = dossier_to_response(dossier)
    serialized = json.dumps(resp.model_dump(mode="json"))

    assert resp.source_format == "yaml"
    assert resp.headline == "Principal Embedded & Networking Engineer"
    assert resp.work_authorization.canadian_citizen is True
    assert resp.work_authorization.us_citizen is False
    assert resp.work_authorization.us_work_authorized is True
    assert len(resp.role_archetypes) == 2
    assert resp.role_archetypes[1].name == "Distributed Telemetry Platform"
    assert [(cat.category, cat.items) for cat in resp.skills] == [
        ("languages", ["C++", "Python", "C"]),
        ("networking", ["DPDK", "eBPF", "BGP", "C++"]),
    ]
    assert resp.verified_skills == ["C++", "Python", "C", "DPDK", "eBPF", "BGP"]
    assert len(resp.experience_highlights) == 1
    assert len(resp.non_experience_guardrails) == 2
    assert resp.non_experience_guardrails[0].keywords == ["CUDA kernel development"]
    assert resp.non_experience_guardrails[0].do_not_claim is True
    assert resp.non_experience_guardrails[0].do_not_ask_again is True
    assert resp.non_experience_guardrails[1].keywords == ["React", "TypeScript"]

    # Ensure personal contact PII is completely stripped
    for pii_value in (
        "candidate@private.example",
        "leak@private.example",
        "555-010-9999",
        "123 Secret St",
        "999-00-1234",
        "1990-01-01",
    ):
        assert pii_value not in serialized


@pytest.mark.parametrize(
    "bad_yaml",
    [
        "not: [valid: yaml",
        "- item1\n- item2\n",
        "just a scalar string",
        "",
        "email: only_pii@example.com\nphone: '555'\n",
    ],
)
def test_yaml_import_rejects_malformed_or_empty_yaml(bad_yaml: str) -> None:
    with pytest.raises(ValueError):
        parse_experience_yaml(bad_yaml)


def test_yaml_import_supports_nested_profile_and_string_work_auth() -> None:
    yaml_text = """
profile:
  headline: "Senior Packet Processing Engineer"
  summary: "Kernel & DPDK data plane builder"
  work_authorization: "Canadian citizen; eligible for TN visa in US"
  email: "hidden@private.test"
technical_skills:
  - C++
  - DPDK
non_experience_skills:
  - CUDA
"""
    parsed = parse_experience_yaml(yaml_text)
    assert parsed.headline == "Senior Packet Processing Engineer"
    assert parsed.summary == "Kernel & DPDK data plane builder"
    assert parsed.work_authorization.canadian_citizen is True
    assert parsed.work_authorization.us_citizen is False
    assert parsed.work_authorization.us_work_authorized is True
    assert parsed.verified_skills == ["C++", "DPDK"]
    assert parsed.skills[0].category == "general"
    assert parsed.non_experience_guardrails[0].skill == "CUDA"


def test_append_to_dossier_merges_skills_guardrails_facts_and_experience(
    db_session: Session,
) -> None:
    seed_defaults(db_session)
    upsert_dossier(
        db_session,
        "local-default",
        DossierUpsertRequest(
            headline="Staff Systems Engineer",
            skills=[SkillCategory(category="languages", items=["C++", "Python"])],
            non_experience_guardrails=[
                NonExperienceGuardrail(skill="CUDA", reason="No GPU kernel work")
            ],
            verified_facts=[
                VerifiedFact(
                    category="scale",
                    statement="Built 100Gbps DPDK packet forwarder in production.",
                    tags=["dpdk"],
                )
            ],
            experience_highlights=[
                ExperienceHighlight(
                    organization="Acme Silicon",
                    role="Staff Engineer",
                    highlights=["Designed zero-copy ring buffers"],
                    technologies=["C++", "DPDK"],
                )
            ],
        ),
    )

    updated = append_to_dossier(
        db_session,
        "local-default",
        DossierAppendRequest(
            skills=[
                SkillCategory(category="languages", items=["Python", "C"]),
                SkillCategory(category="networking", items=["eBPF", "XDP"]),
            ],
            non_experience_guardrails=[
                NonExperienceGuardrail(
                    skill="CUDA",
                    keywords=["cuBLAS"],
                    do_not_claim=True,
                    do_not_ask_again=True,
                ),
                NonExperienceGuardrail(
                    skill="SAP ABAP",
                    reason="Enterprise ERP",
                    do_not_claim=True,
                    do_not_ask_again=True,
                ),
            ],
            verified_facts=[
                VerifiedFact(
                    category="scale",
                    statement="Built 100Gbps DPDK packet forwarder in production.",
                ),
                VerifiedFact(
                    category="telemetry",
                    statement="Led eBPF latency profiler rollout across 4,000 Linux hosts.",
                    tags=["ebpf", "linux"],
                ),
            ],
            experience_highlights=[
                ExperienceHighlight(
                    organization="Acme Silicon",
                    role="Staff Engineer",
                    highlights=["Cut p99 packet jitter by 42%"],
                    technologies=["eBPF"],
                )
            ],
        ),
    )

    resp = dossier_to_response(updated)
    assert [(c.category, c.items) for c in resp.skills] == [
        ("languages", ["C++", "Python", "C"]),
        ("networking", ["eBPF", "XDP"]),
    ]
    assert resp.verified_skills == ["C++", "Python", "C", "eBPF", "XDP"]
    assert len(resp.non_experience_guardrails) == 2
    assert resp.non_experience_guardrails[0].keywords == ["CUDA", "cuBLAS"]
    assert resp.non_experience_guardrails[1].do_not_ask_again is True
    assert len(resp.verified_facts) == 2
    assert resp.experience_highlights[0].highlights == [
        "Designed zero-copy ring buffers",
        "Cut p99 packet jitter by 42%",
    ]
    assert resp.experience_highlights[0].technologies == ["C++", "DPDK", "eBPF"]


def test_yaml_import_supports_long_prose_guardrails() -> None:
    long_rule = (
        "NEVER mention '6 Gbps total throughput' or any aggregate throughput number "
        "without explicitly clarifying that it was measured across multi-core packet-plane "
        "pipelines with zero-copy ring buffers, and do not extrapolate single-core "
        "benchmarks beyond verified telemetry runs across fewer cores."
    )
    assert len(long_rule) > 255

    yaml_text = f"""
headline: Principal Systems Engineer
guardrails:
  - "{long_rule}"
  - rule: "Do not claim production BGP route-reflector administration at Tier-1 ISP scale."
"""
    parsed = parse_experience_yaml(yaml_text)
    assert len(parsed.non_experience_guardrails) == 2
    assert parsed.non_experience_guardrails[0].skill == long_rule
    assert parsed.non_experience_guardrails[1].skill.startswith("Do not claim")
