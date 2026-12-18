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
    EducationEntry,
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
    extract_candidate_header_from_yaml,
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


def test_yaml_import_supports_multi_title_structured_bullets_education_and_publications(
    db_session: Session,
) -> None:
    seed_defaults(db_session)
    yaml_text = """
contact:
  name: "Alex Rivera"
  location: "Vancouver, BC"
  phone: "+1-555-010-4444"
  email: "alex.private@example.org"
  linkedin: "linkedin.com/in/alex-rivera-example"
  work_authorization_long: "Canadian citizen; eligible for TN visa in US"
archetypes:
  systems_ran:
    label: "Senior Packet & Systems Engineer"
    summary_template: "6+ years building Linux kernel networking and high-throughput telemetry."
    priority_skills: ["C++", "DPDK", "Linux"]
skills:
  languages: ["C++20", "Python", "C"]
  networking: ["DPDK", "eBPF", "TCP/IP"]
experience:
  - id: role-recent
    title_telecom: "Senior Packet Systems Engineer"
    title_systems: "Senior Kernel Platform Engineer"
    company: "CoreNet Labs"
    location: "Vancouver, BC"
    dates: "Jan 2022 - Dec 2025"
    bullets:
      - id: bullet-dpdk
        tags: ["DPDK", "C++20", "NICs"]
        facts:
          - "Achieved 40Gbps line-rate packet forwarding across 16 cores."
        telecom: "Designed DPDK rings, cutting tail latency by 38% across C++, Linux, and NICs."
        systems_networking: "Engineered multi-queue packet engine in C++20."
  - id: role-earlier
    title: "Network Software Engineer"
    company: "EdgeWave Systems"
    location: "Toronto, ON"
    dates: "May 2019 - Dec 2021"
    bullets:
      - id: bullet-telemetry
        tags: ["Go", "gRPC"]
        facts:
          - "Reduced control-plane sync time below 120ms."
        telecom: "Built Go telemetry collectors for edge routers, streaming metrics via gRPC."
education:
  - degree: "M.A.Sc. Electrical and Computer Engineering"
    institution: "Pacific Institute of Technology"
    location: "Vancouver, BC"
    dates: "2017 - 2019"
    thesis: "Deterministic Scheduling in Programmable Kernel Dataplanes"
  - degree: "B.Sc. Computer Engineering"
    institution: "Lakeshore University"
    location: "Waterloo, ON"
    dates: "2013 - 2017"
publications:
  - citation: "Rivera, A., et al. 'Zero-Copy NIC Scheduling on Linux.' NetSys Symposium, 2019."
    authors: ["Alex Rivera", "Jordan Lee"]
non_experience:
  - "CUDA kernel development"
"""
    header = extract_candidate_header_from_yaml(yaml_text)
    assert header is not None
    assert header.full_name == "Alex Rivera"
    assert header.location == "Vancouver, BC"
    assert header.phone == "+1-555-010-4444"
    assert header.email == "alex.private@example.org"
    assert header.linkedin == "linkedin.com/in/alex-rivera-example"

    dossier = import_dossier_yaml(db_session, "local-default", yaml_text)
    resp = dossier_to_response(dossier)
    serialized = json.dumps(resp.model_dump(mode="json"))

    # Both roles preserved (multi-title role NOT dropped!) and headline/summary populated
    assert resp.headline == "Senior Packet & Systems Engineer"
    assert "6+ years building Linux kernel networking" in (resp.summary or "")
    assert resp.work_authorization.canadian_citizen is True
    assert resp.work_authorization.us_work_authorized is True

    assert len(resp.experience_highlights) == 2
    recent = resp.experience_highlights[0]
    assert recent.organization == "CoreNet Labs"
    assert recent.role == "Senior Packet Systems Engineer"
    assert recent.location == "Vancouver, BC"
    assert recent.period == "Jan 2022 - Dec 2025"
    assert recent.title_variants == {
        "telecom": "Senior Packet Systems Engineer",
        "systems": "Senior Kernel Platform Engineer",
    }
    # Commas inside prose bullet are NOT split; 'id' and 'tags' are not emitted as bullets;
    # structured dict emits 1 clean prose bullet while facts live in verified_facts.
    assert recent.highlights == [
        "Designed DPDK rings, cutting tail latency by 38% across C++, Linux, and NICs."
    ]
    assert "bullet-dpdk" not in recent.highlights
    assert "DPDK" not in recent.highlights
    assert {"DPDK", "C++20", "NICs"}.issubset(set(recent.technologies))
    assert any(
        f.statement == "Achieved 40Gbps line-rate packet forwarding across 16 cores."
        and f.category == "experience_fact"
        for f in resp.verified_facts
    )
    assert any(
        f.statement == "Reduced control-plane sync time below 120ms."
        for f in resp.verified_facts
    )

    # Education & Publications preserved
    assert len(resp.education) == 2
    assert resp.education[0].degree == "M.A.Sc. Electrical and Computer Engineering"
    assert resp.education[0].institution == "Pacific Institute of Technology"
    assert resp.education[0].location == "Vancouver, BC"
    assert resp.education[0].period == "2017 - 2019"
    assert (
        resp.education[0].note
        == "Thesis: Deterministic Scheduling in Programmable Kernel Dataplanes"
    )
    assert len(resp.publications) == 1
    assert "Zero-Copy NIC Scheduling on Linux" in resp.publications[0]

    # Strict PII stripping from DossierResponse
    for pii_val in (
        "alex.private@example.org",
        "+1-555-010-4444",
        "linkedin.com/in/alex-rivera-example",
        "Alex Rivera",
    ):
        assert pii_val not in serialized


def test_upsert_dossier_preserves_omitted_education_and_publications(
    db_session: Session,
) -> None:
    seed_defaults(db_session)
    edu = [
        EducationEntry(
            degree="M.A.Sc. Computer Engineering",
            institution="Pacific Institute of Technology",
            location="Vancouver, BC",
            period="2017 - 2019",
        )
    ]
    pubs = ['Rivera, A. "NIC Scheduling." NetSys, 2019.']

    upsert_dossier(
        db_session,
        "local-default",
        DossierUpsertRequest(
            headline="Systems Engineer",
            education=edu,
            publications=pubs,
        ),
    )

    # Updating headline without specifying education/publications preserves them
    after_partial = upsert_dossier(
        db_session,
        "local-default",
        DossierUpsertRequest(headline="Staff Systems Engineer"),
    )
    resp_partial = dossier_to_response(after_partial)
    assert resp_partial.headline == "Staff Systems Engineer"
    assert resp_partial.education == edu
    assert resp_partial.publications == pubs

    # Explicitly passing empty lists clears them
    after_clear = upsert_dossier(
        db_session,
        "local-default",
        DossierUpsertRequest(
            headline="Staff Systems Engineer",
            education=[],
            publications=[],
        ),
    )
    resp_clear = dossier_to_response(after_clear)
    assert resp_clear.education == []
    assert resp_clear.publications == []


def test_extract_candidate_header_supports_address_and_link_aliases() -> None:
    yaml_with_address = """
personal_info:
  name: "Alex Rivera"
  email: "alex@example.org"
  address: "Vancouver, BC"
  linkedin_url: "linkedin.com/in/alex-rivera"
  github_url: "github.com/arivera"
  portfolio: "https://alexrivera.dev"
"""
    header = extract_candidate_header_from_yaml(yaml_with_address)
    assert header is not None
    assert header.full_name == "Alex Rivera"
    assert header.email == "alex@example.org"
    assert header.location == "Vancouver, BC"
    assert header.linkedin == "linkedin.com/in/alex-rivera"
    assert header.github == "github.com/arivera"
    assert header.website == "https://alexrivera.dev"

    yaml_with_both = """
personal_info:
  location: "Toronto, ON"
  address: "123 Backup Rd, Toronto, ON"
"""
    precedence_header = extract_candidate_header_from_yaml(yaml_with_both)
    assert precedence_header is not None
    assert precedence_header.location == "Toronto, ON"
