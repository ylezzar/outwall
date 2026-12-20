"""Unit tests for user-scoped Dossier CRUD, YAML import, and PII stripping."""

from __future__ import annotations

import json
from datetime import date

import pytest
import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from outwall.config import get_settings
from outwall.models import Dossier, User
from outwall.schemas import (
    DossierAppendRequest,
    DossierUpsertRequest,
    DossierYamlExportResponse,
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
    _flatten_strings,
    append_to_dossier,
    dossier_to_response,
    export_dossier_yaml,
    extract_candidate_header_from_yaml,
    get_dossier,
    import_dossier_yaml,
    parse_experience_yaml,
    upsert_dossier,
)
from outwall.services.experience import (
    compute_effective_yoe,
    compute_merged_experience_months,
    highest_degree_rank,
    parse_period_interval,
    round_yoe_half_up,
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


def test_experience_half_up_rounding_and_period_merging() -> None:
    assert round_yoe_half_up(5.75) == 6
    assert round_yoe_half_up(5.5) == 6
    assert round_yoe_half_up(5.4) == 5
    assert round_yoe_half_up(2.5) == 3

    highlights = [
        ExperienceHighlight(role="Senior Developer", period="Oct 2021 – Dec 2025"),
        ExperienceHighlight(role="Software Engineer II", period="Mar 2020 – Oct 2021"),
    ]
    assert compute_merged_experience_months(highlights) == 69
    assert compute_effective_yoe(None, highlights) == 6

    # Overlapping concurrent roles must not double-count
    overlapping = [
        ExperienceHighlight(role="Role A", period="Jan 2020 - Dec 2022"),
        ExperienceHighlight(role="Role B", period="Jun 2021 – Jun 2023"),
    ]
    assert compute_merged_experience_months(overlapping) == 41  # Jan 2020 to Jun 2023
    assert compute_effective_yoe(None, overlapping) == 3

    # Present / Current / Now with fixed reference_date
    current_role = [ExperienceHighlight(role="Lead", period="2022 – Present")]
    assert parse_period_interval("2022 – Present", reference_date=date(2026, 7, 1)) == (
        2022 * 12,
        2026 * 12 + 6,
    )
    assert (
        compute_merged_experience_months(current_role, reference_date=date(2026, 7, 1)) == 54
    )
    assert compute_effective_yoe(None, current_role, reference_date=date(2026, 7, 1)) == 5

    # Full month names and YYYY-MM format
    assert compute_merged_experience_months(
        [ExperienceHighlight(role="Eng", period="January 2020 to January 2026")]
    ) == 72
    assert compute_merged_experience_months(
        [ExperienceHighlight(role="Eng", period="2020-02 - 2022-02")]
    ) == 24

    # Empty or unparseable periods return None
    assert compute_effective_yoe(None, []) is None
    assert (
        compute_effective_yoe(
            None,
            [
                ExperienceHighlight(role="A", period="Various"),
                ExperienceHighlight(role="B", period="2024 - 2022"),
                ExperienceHighlight(role="C", period=None),
            ],
        )
        is None
    )

    # Explicit override always wins over periods
    assert compute_effective_yoe(5.75, []) == 6
    assert compute_effective_yoe(5.4, highlights) == 5


def test_highest_degree_rank_classification() -> None:
    assert highest_degree_rank(None) == 0
    assert highest_degree_rank([]) == 0
    assert highest_degree_rank([EducationEntry(degree="Diploma in IT", institution="X")]) == 0
    assert (
        highest_degree_rank(
            [EducationEntry(degree="B.Sc. Computer Science", institution="U")]
        )
        == 1
    )
    assert (
        highest_degree_rank(
            [EducationEntry(degree="M.A.Sc. Electrical and Computer Engineering", institution="U")]
        )
        == 2
    )
    assert (
        highest_degree_rank(
            [
                EducationEntry(degree="B.Sc. CS", institution="U"),
                EducationEntry(degree="Ph.D. Computer Engineering", institution="U"),
            ]
        )
        == 3
    )


def test_dossier_yoe_override_overages_patch_and_yaml_preservation(
    db_session: Session,
) -> None:
    seed_defaults(db_session)

    # Explicit 5.75 rounds half-up to 6 and defaults overages to 2/4
    created = upsert_dossier(
        db_session,
        "local-default",
        DossierUpsertRequest(
            headline="Systems Engineer",
            years_of_experience=5.75,
        ),
    )
    resp = dossier_to_response(created)
    assert resp.years_of_experience == 5.75
    assert resp.yoe_green_max_overage == 2
    assert resp.yoe_amber_max_overage == 4
    assert resp.effective_years_of_experience == 6

    # Update custom overages and verify PATCH preserves YoE override & overages
    upsert_dossier(
        db_session,
        "local-default",
        DossierUpsertRequest(
            headline="Systems Engineer",
            years_of_experience=5.5,
            yoe_green_max_overage=1,
            yoe_amber_max_overage=3,
        ),
    )
    patched = append_to_dossier(
        db_session,
        "local-default",
        DossierAppendRequest(
            verified_facts=[VerifiedFact(statement="Tuned XDP packet drop below 0.1%.")]
        ),
    )
    patched_resp = dossier_to_response(patched)
    assert patched_resp.years_of_experience == 5.5
    assert patched_resp.yoe_green_max_overage == 1
    assert patched_resp.yoe_amber_max_overage == 3
    assert patched_resp.effective_years_of_experience == 6

    # Re-importing YAML omitting overage keys preserves customized overages (1, 3)
    yaml_without_overages = """
headline: "Systems Engineer"
experience:
  - role: "Senior Dev"
    period: "Oct 2021 – Dec 2025"
  - role: "Dev II"
    period: "Mar 2020 – Oct 2021"
"""
    reimported = import_dossier_yaml(db_session, "local-default", yaml_without_overages)
    reimported_resp = dossier_to_response(reimported)
    assert reimported_resp.years_of_experience is None
    assert reimported_resp.effective_years_of_experience == 6
    assert reimported_resp.yoe_green_max_overage == 1
    assert reimported_resp.yoe_amber_max_overage == 3

    # Importing YAML with explicit yoe alias and overages overrides them
    yaml_with_yoe = """
headline: "Systems Engineer"
yoe: 5.4
yoe_green_max_overage: 2
yoe_amber_max_overage: 5
"""
    explicit = import_dossier_yaml(db_session, "local-default", yaml_with_yoe)
    explicit_resp = dossier_to_response(explicit)
    assert explicit_resp.years_of_experience == 5.4
    assert explicit_resp.effective_years_of_experience == 5
    assert explicit_resp.yoe_green_max_overage == 2
    assert explicit_resp.yoe_amber_max_overage == 5

    # Invalid YAML overage relationship rejected
    with pytest.raises(ValueError, match="yoe_amber_max_overage"):
        parse_experience_yaml("headline: X\nyoe_green_max_overage: 5\nyoe_amber_max_overage: 3\n")

    # Partial YAML override conflicting with persisted amber raises ValueError
    with pytest.raises(ValueError, match="yoe_amber_max_overage"):
        import_dossier_yaml(
            db_session,
            "local-default",
            "headline: X\nyoe_green_max_overage: 8\n",
        )


def test_dossier_upsert_validation_rejects_invalid_yoe_bounds() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        DossierUpsertRequest(yoe_green_max_overage=5, yoe_amber_max_overage=3)
    with pytest.raises(ValidationError):
        DossierUpsertRequest(yoe_green_max_overage=-1)
    with pytest.raises(ValidationError):
        DossierUpsertRequest(yoe_amber_max_overage=31)
    with pytest.raises(ValidationError):
        DossierUpsertRequest(yoe_green_max_overage=21, yoe_amber_max_overage=25)
    with pytest.raises(ValidationError):
        DossierUpsertRequest(years_of_experience=-0.5)
    with pytest.raises(ValidationError):
        DossierUpsertRequest(years_of_experience=61.0)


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


_CANONICAL_EXPORT_TOP_LEVEL_KEYS = [
    "headline",
    "summary",
    "work_authorization",
    "role_archetypes",
    "skills",
    "experience_highlights",
    "verified_facts",
    "education",
    "publications",
    "non_experience_guardrails",
    "years_of_experience",
    "yoe_green_max_overage",
    "yoe_amber_max_overage",
]


def _rich_dossier_payload() -> DossierUpsertRequest:
    return DossierUpsertRequest(
        headline="Staff Systems & Networking Engineer",
        summary="10+ years in Linux kernel networking, C++20, and DPDK dataplanes.",
        work_authorization=WorkAuthorization(
            us_citizen=False,
            canadian_citizen=True,
            us_work_authorized=False,
            canada_work_authorized=True,
            requires_sponsorship=True,
            has_security_clearance=False,
            security_clearances=["Reliability Screening"],
            itar_eligible=False,
            notes="Canadian citizen; no U.S. work authorization.",
        ),
        role_archetypes=[
            RoleArchetype(
                name="Kernel & Data Plane",
                description="High-throughput packet processing and Linux networking",
                target_titles=["Staff Network Engineer", "Principal Kernel Engineer"],
                key_strengths=["DPDK", "eBPF", "C++"],
                priority=10,
            ),
            RoleArchetype(name="Telemetry Platform", priority=20),
        ],
        skills=[
            SkillCategory(
                category="Systems",
                items=["DPDK (mbuf, memif, eventdev/DSW, trace)", "eBPF", "C++"],
            ),
            SkillCategory(category="Tooling", items=["Tools [a, b]", "Go"]),
        ],
        verified_skills=["C++", "Python"],
        experience_highlights=[
            ExperienceHighlight(
                organization="Acme Silicon",
                role="Staff Systems Engineer",
                location="Vancouver, BC",
                period="2022 - Present",
                title_variants={
                    "telecom": "Senior Packet Systems Engineer",
                    "systems": "Senior Kernel Engineer",
                },
                highlights=[
                    "Designed DPDK packet pipelines",
                    "Cut tail latency by 38%",
                ],
                technologies=["C++", "DPDK (mbuf, memif)", "Linux"],
            )
        ],
        verified_facts=[
            VerifiedFact(
                category="performance",
                statement="Achieved 40Gbps line-rate forwarding.",
                tags=["DPDK", "throughput"],
                source="manual",
            ),
            VerifiedFact(
                category="scope",
                statement="Mentored four kernel engineers.",
                source="manual",
            ),
        ],
        education=[
            EducationEntry(
                degree="M.A.Sc. Electrical Engineering",
                institution="Pacific Institute of Technology",
                location="Vancouver, BC",
                period="2017 - 2019",
                note="Thesis: Kernel Dataplanes",
            )
        ],
        publications=['Rivera, A. "Zero-Copy Scheduling." NetSys, 2019.'],
        non_experience_guardrails=[
            NonExperienceGuardrail(
                skill="CUDA kernel development",
                keywords=["CUDA", "cuBLAS"],
                reason="No GPU kernel experience",
                require_mandatory_context=True,
                do_not_claim=True,
                do_not_ask_again=True,
            ),
            NonExperienceGuardrail(
                skill="SAP ABAP",
                reason="No ERP work",
                require_mandatory_context=False,
                do_not_claim=True,
                do_not_ask_again=False,
            ),
        ],
        years_of_experience=5.75,
        yoe_green_max_overage=1,
        yoe_amber_max_overage=3,
    )


def test_dossier_yaml_export_response_schema_fields() -> None:
    schema = DossierYamlExportResponse.model_json_schema()
    assert set(schema["properties"]) == {"filename", "yaml_content"}
    assert schema["required"] == ["filename", "yaml_content"]
    response = DossierYamlExportResponse(
        filename="master_experience.yaml",
        yaml_content="headline: Staff Systems Engineer\n",
    )
    assert response.filename == "master_experience.yaml"
    assert response.yaml_content.startswith("headline:")


def test_flatten_strings_splits_commas_only_outside_brackets() -> None:
    assert _flatten_strings("DPDK (mbuf, memif, eventdev/DSW, trace)") == [
        "DPDK (mbuf, memif, eventdev/DSW, trace)"
    ]
    assert _flatten_strings("Tools [a, b]") == ["Tools [a, b]"]
    assert _flatten_strings("C++, Python, Go") == ["C++", "Python", "Go"]
    assert _flatten_strings(["C++", "c++", "Python, Go"]) == [
        "C++",
        "Python",
        "Go",
    ]
    assert _flatten_strings("Unclosed (a, b") == ["Unclosed (a, b"]
    assert _flatten_strings("Mismatch ) a, b") == ["Mismatch ) a", "b"]


def test_yaml_import_prefers_categorized_skills_and_keeps_flat_fallback() -> None:
    parsed = parse_experience_yaml(
        """
skills:
  Languages: ["C++", "Go"]
verified_skills: ["C++", "Python"]
"""
    )
    assert [(cat.category, cat.items) for cat in parsed.skills] == [
        ("Languages", ["C++", "Go"])
    ]
    assert parsed.verified_skills == ["C++", "Python", "Go"]

    list_shape = parse_experience_yaml(
        """
skills:
  - category: Systems
    items: ["DPDK (mbuf, memif, eventdev/DSW, trace)", "C++"]
"""
    )
    assert [(cat.category, cat.items) for cat in list_shape.skills] == [
        ("Systems", ["DPDK (mbuf, memif, eventdev/DSW, trace)", "C++"])
    ]

    flat_only = parse_experience_yaml(
        """
verified_skills: ["C++", "Python", "Go"]
"""
    )
    assert [(cat.category, cat.items) for cat in flat_only.skills] == [
        ("general", ["C++", "Python", "Go"])
    ]
    assert flat_only.verified_skills == ["C++", "Python", "Go"]


def test_yaml_import_title_variants_alias_and_explicit_work_authorization_flags() -> None:
    parsed = parse_experience_yaml(
        """
work_authorization:
  us_citizen: true
  canadian_citizen: false
  us_work_authorized: false
  canada_work_authorized: false
  requires_sponsorship: true
  has_security_clearance: false
  security_clearances: ["Secret"]
  itar_eligible: false
  notes: "Explicit flags"
experience_highlights:
  - organization: "Acme"
    role: "Staff Systems Engineer"
    title_variants:
      telecom: "Senior Packet Systems Engineer"
      systems: "Senior Kernel Engineer"
    highlights: ["Built packet pipelines"]
    technologies: ["C++", "DPDK"]
"""
    )
    assert parsed.work_authorization == WorkAuthorization(
        us_citizen=True,
        canadian_citizen=False,
        us_work_authorized=False,
        canada_work_authorized=False,
        requires_sponsorship=True,
        has_security_clearance=False,
        security_clearances=["Secret"],
        itar_eligible=False,
        notes="Explicit flags",
    )
    assert parsed.experience_highlights[0].title_variants == {
        "telecom": "Senior Packet Systems Engineer",
        "systems": "Senior Kernel Engineer",
    }

    # Legacy YAML without explicit flags keeps derived citizenship/clearance behavior.
    legacy = parse_experience_yaml(
        """
work_authorization:
  citizenships: ["Canada"]
  authorized_countries: ["Canada", "United States"]
  clearances: ["Secret"]
"""
    )
    assert legacy.work_authorization.us_citizen is False
    assert legacy.work_authorization.canadian_citizen is True
    assert legacy.work_authorization.us_work_authorized is True
    assert legacy.work_authorization.canada_work_authorized is True
    assert legacy.work_authorization.has_security_clearance is True
    assert legacy.work_authorization.itar_eligible is False


def test_export_dossier_yaml_uses_canonical_keys_and_omits_derived_fields(
    db_session: Session,
) -> None:
    seed_defaults(db_session)
    dossier = upsert_dossier(db_session, "local-default", _rich_dossier_payload())

    exported = export_dossier_yaml(dossier)
    assert exported == export_dossier_yaml(dossier)
    loaded = yaml.safe_load(exported)

    assert list(loaded.keys()) == _CANONICAL_EXPORT_TOP_LEVEL_KEYS
    assert list(loaded["work_authorization"].keys()) == [
        "us_citizen",
        "canadian_citizen",
        "us_work_authorized",
        "canada_work_authorized",
        "requires_sponsorship",
        "has_security_clearance",
        "security_clearances",
        "itar_eligible",
        "notes",
    ]
    assert list(loaded["role_archetypes"][0].keys()) == [
        "name",
        "description",
        "target_titles",
        "key_strengths",
        "priority",
    ]
    assert list(loaded["skills"][0].keys()) == ["category", "items"]
    assert list(loaded["experience_highlights"][0].keys()) == [
        "organization",
        "role",
        "location",
        "period",
        "title_variants",
        "highlights",
        "technologies",
    ]
    assert list(loaded["verified_facts"][0].keys()) == [
        "category",
        "statement",
        "tags",
        "source",
    ]
    assert list(loaded["education"][0].keys()) == [
        "degree",
        "institution",
        "location",
        "period",
        "note",
    ]
    assert list(loaded["non_experience_guardrails"][0].keys()) == [
        "skill",
        "keywords",
        "reason",
        "require_mandatory_context",
        "do_not_claim",
        "do_not_ask_again",
    ]

    # Exact skill category names and items, without re-splitting inner commas.
    assert loaded["skills"] == [
        {
            "category": "Systems",
            "items": ["DPDK (mbuf, memif, eventdev/DSW, trace)", "eBPF", "C++"],
        },
        {"category": "Tooling", "items": ["Tools [a, b]", "Go"]},
    ]

    for forbidden in (
        "id",
        "user_id",
        "verified_skills",
        "effective_years_of_experience",
        "source_format",
        "created_at",
        "updated_at",
    ):
        assert forbidden not in loaded
    for section in (
        "role_archetypes",
        "skills",
        "experience_highlights",
        "verified_facts",
        "education",
        "non_experience_guardrails",
    ):
        for entry in loaded[section]:
            assert "id" not in entry
            assert "created_at" not in entry
            assert "added_at" not in entry


def test_export_dossier_yaml_keeps_canonical_keys_for_empty_dossier(
    db_session: Session,
) -> None:
    seed_defaults(db_session)
    dossier = upsert_dossier(db_session, "local-default", DossierUpsertRequest())
    loaded = yaml.safe_load(export_dossier_yaml(dossier))

    assert list(loaded.keys()) == _CANONICAL_EXPORT_TOP_LEVEL_KEYS
    assert loaded["headline"] is None
    assert loaded["summary"] is None
    assert loaded["role_archetypes"] == []
    assert loaded["skills"] == []
    assert loaded["verified_facts"] == []
    assert loaded["non_experience_guardrails"] == []
    assert loaded["years_of_experience"] is None
    assert loaded["yoe_green_max_overage"] == 2
    assert loaded["yoe_amber_max_overage"] == 4


def test_export_import_round_trip_is_lossless(db_session: Session) -> None:
    seed_defaults(db_session)
    source_dossier = upsert_dossier(db_session, "local-default", _rich_dossier_payload())
    source = dossier_to_response(source_dossier)
    exported = export_dossier_yaml(source_dossier)

    reimported_dossier = import_dossier_yaml(db_session, "local-default", exported)
    reimported = dossier_to_response(reimported_dossier)

    assert reimported.source_format == "yaml"
    assert reimported.headline == source.headline
    assert reimported.summary == source.summary
    assert reimported.work_authorization == source.work_authorization
    assert reimported.role_archetypes == source.role_archetypes
    assert reimported.skills == source.skills
    assert reimported.experience_highlights == source.experience_highlights
    assert reimported.experience_highlights[0].title_variants == {
        "telecom": "Senior Packet Systems Engineer",
        "systems": "Senior Kernel Engineer",
    }
    assert [
        (fact.category, fact.statement, fact.tags, fact.source)
        for fact in reimported.verified_facts
    ] == [
        (fact.category, fact.statement, fact.tags, fact.source)
        for fact in source.verified_facts
    ]
    assert reimported.education == source.education
    assert reimported.publications == source.publications
    assert [
        guardrail.model_dump(exclude={"added_at"})
        for guardrail in reimported.non_experience_guardrails
    ] == [
        guardrail.model_dump(exclude={"added_at"})
        for guardrail in source.non_experience_guardrails
    ]
    assert reimported.years_of_experience == 5.75
    assert reimported.yoe_green_max_overage == 1
    assert reimported.yoe_amber_max_overage == 3


def test_export_import_round_trip_preserves_null_headline_and_summary(
    db_session: Session,
) -> None:
    seed_defaults(db_session)
    source_dossier = upsert_dossier(
        db_session,
        "local-default",
        DossierUpsertRequest(
            role_archetypes=[
                RoleArchetype(
                    name="Kernel & Data Plane",
                    description="Derived description that must not replace explicit null summary.",
                    priority=10,
                )
            ]
        ),
    )
    reimported = dossier_to_response(
        import_dossier_yaml(db_session, "local-default", export_dossier_yaml(source_dossier))
    )
    assert reimported.headline is None
    assert reimported.summary is None
    assert reimported.role_archetypes[0].name == "Kernel & Data Plane"


def test_export_dossier_yaml_has_no_contact_pii_and_leaves_header_file_untouched(
    db_session: Session,
) -> None:
    seed_defaults(db_session)
    header_dir = get_settings().tailor_output_dir
    header_dir.mkdir(parents=True, exist_ok=True)
    header_path = header_dir / "local-default_header.json"
    header_payload = {
        "full_name": "Alex Rivera",
        "email": "alex.private@example.org",
        "phone": "+1-555-010-4444",
        "location": "123 Secret Header Lane, Ottawa, ON",
    }
    header_path.write_text(json.dumps(header_payload), encoding="utf-8")
    before = header_path.read_bytes()

    dossier = upsert_dossier(db_session, "local-default", _rich_dossier_payload())
    exported = export_dossier_yaml(dossier)

    for pii_value in (
        "Alex Rivera",
        "alex.private@example.org",
        "+1-555-010-4444",
        "123 Secret Header Lane, Ottawa, ON",
    ):
        assert pii_value not in exported
    assert "email" not in exported.lower()
    assert "phone" not in exported.lower()
    assert header_path.read_bytes() == before
