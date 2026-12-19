"""Unit tests for deterministic hard-rule Red Flare enforcement."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from outwall.schemas import (
    EducationEntry,
    FlareScoreOutput,
    NonExperienceGuardrail,
    WorkAuthorization,
)
from outwall.scoring.hard_rules import (
    apply_hard_rules,
    extract_required_years_of_experience,
)


def _green_output(score: int = 88) -> FlareScoreOutput:
    return FlareScoreOutput(
        score=score,
        flare="green",
        landing_odds="High",
        best_archetype="Kernel & Data Plane",
        dealbreakers=[],
        why_fit="Strong Linux kernel, C++, and DPDK background.",
        main_gap="Minor telemetry tooling ramp-up.",
        resume_angle="Lead with 100Gbps packet processing benchmarks.",
    )


@pytest.mark.parametrize(
    "jd_text",
    [
        "Candidates must be a U.S. citizen to work on this program.",
        "This role requires US citizenship due to federal contract terms.",
        "Active TS/SCI security clearance required on day one.",
        "Must hold an active Secret clearance or ability to obtain DoD clearance.",
        "Subject to ITAR export control regulations; U.S. Person status required.",
    ],
)
def test_citizenship_clearance_itar_forces_red_flare(jd_text: str) -> None:
    res = apply_hard_rules(
        _green_output(91),
        title="Staff Network Engineer",
        description_text=jd_text,
        work_authorization=WorkAuthorization(us_citizen=False, has_security_clearance=False),
    )
    assert res.triggered is True
    assert res.output.flare == "red"
    assert res.output.landing_odds == "Skip"
    assert res.output.score <= 35
    assert len(res.output.dealbreakers) >= 1


def test_authorized_candidate_is_not_overridden_by_citizenship_or_clearance() -> None:
    jd = (
        "Must be a U.S. citizen with an active TS/SCI clearance. "
        "Program operates under ITAR."
    )
    res = apply_hard_rules(
        _green_output(89),
        title="Staff Systems Engineer",
        description_text=jd,
        work_authorization=WorkAuthorization(
            us_citizen=True,
            has_security_clearance=True,
            security_clearances=["TS/SCI"],
            itar_eligible=True,
        ),
    )
    assert res.triggered is False
    assert res.output.flare == "green"
    assert res.output.landing_odds == "High"
    assert res.output.score == 89


@pytest.mark.parametrize(
    "benign_text",
    [
        "We are an Equal Opportunity Employer regardless of race, religion, or citizenship.",
        "We strive to be a responsible corporate citizen across our global offices.",
        "Applicants must be a U.S. citizen or permanent resident authorized to work.",
    ],
)
def test_eeo_and_benign_phrases_do_not_false_trigger(benign_text: str) -> None:
    res = apply_hard_rules(
        _green_output(85),
        title="Senior Networking Engineer",
        description_text=benign_text,
        work_authorization=WorkAuthorization(us_citizen=False),
    )
    assert res.triggered is False
    assert res.output.flare == "green"


def test_non_experience_guardrail_mandatory_vs_preferred_sections() -> None:
    guardrails = [
        NonExperienceGuardrail(
            skill="CUDA kernel development",
            keywords=["CUDA"],
            reason="No GPU kernel background",
            require_mandatory_context=True,
        )
    ]

    mandatory_jd = """
Minimum Qualifications:
- 5+ years of C++ systems programming
- 3+ years of CUDA kernel development
"""
    res_mandatory = apply_hard_rules(
        _green_output(86),
        title="Systems Performance Engineer",
        description_text=mandatory_jd,
        non_experience_guardrails=guardrails,
    )
    assert res_mandatory.triggered is True
    assert res_mandatory.output.flare == "red"
    assert res_mandatory.output.landing_odds == "Skip"
    assert res_mandatory.output.score <= 35
    assert any("CUDA kernel development" in d for d in res_mandatory.output.dealbreakers)

    preferred_only_jd = """
Minimum Qualifications:
- 5+ years of C++ and Linux networking

Preferred Qualifications:
- Familiarity with CUDA is a nice-to-have bonus
"""
    res_preferred = apply_hard_rules(
        _green_output(86),
        title="Systems Performance Engineer",
        description_text=preferred_only_jd,
        non_experience_guardrails=guardrails,
    )
    assert res_preferred.triggered is False
    assert res_preferred.output.flare == "green"
    assert res_preferred.output.score == 86


def test_non_experience_guardrail_in_title_and_unconditional_mode() -> None:
    res_title = apply_hard_rules(
        _green_output(82),
        title="Senior Rust & eBPF Engineer",
        description_text="Build low-latency network telemetry.",
        non_experience_guardrails=[NonExperienceGuardrail(skill="Rust")],
    )
    assert res_title.triggered is True
    assert res_title.output.flare == "red"

    res_unconditional = apply_hard_rules(
        _green_output(82),
        title="Platform Engineer",
        description_text="Preferred Qualifications:\n- Nice to have: Ruby on Rails",
        non_experience_guardrails=[
            NonExperienceGuardrail(skill="Ruby", require_mandatory_context=False)
        ],
    )
    assert res_unconditional.triggered is True
    assert res_unconditional.output.flare == "red"


def test_salary_below_floor_triggers_red_while_unlisted_and_straddles_preserve() -> None:
    res_below = apply_hard_rules(
        _green_output(90),
        title="Staff Network Engineer",
        description_text="Build DPDK data planes.",
        salary_status="below_floor",
        salary_max=140000,
        salary_currency="USD",
        matched_territory_floor=185000,
        floor_currency="USD",
    )
    assert res_below.triggered is True
    assert res_below.output.flare == "red"
    assert res_below.output.landing_odds == "Skip"
    assert res_below.output.score <= 35

    res_unlisted = apply_hard_rules(
        _green_output(90),
        title="Staff Network Engineer",
        description_text="Build DPDK data planes.",
        salary_status="unlisted",
        matched_territory_floor=185000,
        floor_currency="USD",
    )
    assert res_unlisted.triggered is False
    assert res_unlisted.output.flare == "green"

    res_straddles = apply_hard_rules(
        _green_output(84),
        title="Staff Network Engineer",
        description_text="Build DPDK data planes.",
        salary_status="straddles_floor",
        salary_max=250000,
        salary_currency="USD",
        matched_territory_floor=185000,
        floor_currency="USD",
    )
    assert res_straddles.triggered is False
    assert res_straddles.output.flare == "green"


def test_strict_flare_output_rejects_invalid_values() -> None:
    with pytest.raises(ValidationError):
        FlareScoreOutput(
            score=105,
            flare="green",
            landing_odds="High",
            best_archetype="Kernel",
            dealbreakers=[],
            why_fit="Great",
            main_gap="None",
            resume_angle="Lead with Linux",
        )

    with pytest.raises(ValidationError):
        FlareScoreOutput(
            score=75,
            flare="blue",  # type: ignore[arg-type]
            landing_odds="Maybe",  # type: ignore[arg-type]
            best_archetype="Kernel",
            dealbreakers=[],
            why_fit="Great",
            main_gap="None",
            resume_angle="Lead with Linux",
        )


def test_yoe_within_green_band_preserves_green_flare() -> None:
    for jd in (
        "Minimum Qualifications:\n- 8+ years of software engineering experience in C++",
        "Requirements:\n- 7–10 years of experience building distributed networking systems",
        "Requirements:\n- 6 to 9 years of Linux kernel experience",
    ):
        res = apply_hard_rules(
            _green_output(88),
            title="Senior Systems Engineer",
            description_text=jd,
            effective_yoe=6,
            yoe_green_max_overage=2,
            yoe_amber_max_overage=4,
        )
        assert res.triggered is False
        assert res.severity == "none"
        assert res.output.flare == "green"
        assert res.output.landing_odds == "High"
        assert res.output.score == 88


def test_yoe_amber_band_caps_green_and_preserves_existing_amber_or_red() -> None:
    acme_cloud_jd = """
About Acme Cloud
For over 15 years, Acme Cloud has delivered cloud security at scale.

What We're Looking For
- 10+ years of software engineering experience with C++ and Linux networking
- Deep understanding of TCP/IP and distributed proxies
"""
    res_green = apply_hard_rules(
        _green_output(88),
        title="Staff Software Engineer",
        description_text=acme_cloud_jd,
        effective_yoe=6,
        yoe_green_max_overage=2,
        yoe_amber_max_overage=4,
    )
    assert res_green.triggered is True
    assert res_green.severity == "amber"
    assert res_green.output.flare == "amber"
    assert res_green.output.landing_odds == "Stretch"
    assert res_green.output.score <= 74
    assert "10+" in res_green.output.main_gap
    assert res_green.output.dealbreakers == []
    assert len(res_green.reasons) == 1

    # Already-amber verdict stays untouched
    amber_in = FlareScoreOutput(
        score=70,
        flare="amber",
        landing_odds="Stretch",
        best_archetype="Kernel & Data Plane",
        dealbreakers=[],
        why_fit="Strong stack match.",
        main_gap="Stretch on total YoE.",
        resume_angle="Lead with dataplane impact.",
    )
    res_amber = apply_hard_rules(
        amber_in,
        title="Staff Software Engineer",
        description_text="Requirements:\n- 9+ years of experience in networking",
        effective_yoe=6,
        yoe_green_max_overage=2,
        yoe_amber_max_overage=4,
    )
    assert res_amber.triggered is False
    assert res_amber.severity == "none"
    assert res_amber.output == amber_in

    # Already-red verdict stays untouched
    red_in = FlareScoreOutput(
        score=30,
        flare="red",
        landing_odds="Skip",
        best_archetype="Kernel & Data Plane",
        dealbreakers=["Missing domain background"],
        why_fit="Some C++.",
        main_gap="Domain mismatch.",
        resume_angle="Skip.",
    )
    res_red = apply_hard_rules(
        red_in,
        title="Staff Software Engineer",
        description_text="Requirements:\n- 10+ years of experience in networking",
        effective_yoe=6,
        yoe_green_max_overage=2,
        yoe_amber_max_overage=4,
    )
    assert res_red.triggered is False
    assert res_red.output == red_in


@pytest.mark.parametrize(
    "jd_text",
    [
        "Minimum Qualifications:\n- 11+ years of software engineering experience",
        "Requirements:\n- 12+ years of industry experience in networking systems",
        "Requirements:\n- Minimum of 15 years of experience architecting cloud platforms",
    ],
)
def test_yoe_above_amber_ceiling_forces_red_flare(jd_text: str) -> None:
    amber_input = FlareScoreOutput(
        score=72,
        flare="amber",
        landing_odds="Stretch",
        best_archetype="Kernel & Data Plane",
        dealbreakers=[],
        why_fit="Strong C++ match.",
        main_gap="YoE gap.",
        resume_angle="Lead with benchmarks.",
    )
    res = apply_hard_rules(
        amber_input,
        title="Principal Engineer",
        description_text=jd_text,
        effective_yoe=6,
        yoe_green_max_overage=2,
        yoe_amber_max_overage=4,
    )
    assert res.triggered is True
    assert res.severity == "red"
    assert res.output.flare == "red"
    assert res.output.landing_odds == "Skip"
    assert res.output.score <= 35
    assert any("years of experience" in d for d in res.output.dealbreakers)


def test_yoe_ignores_preferred_sections_and_company_history() -> None:
    jd = """
About the Company
For over 15 years, Acme Corp has delivered high-availability networking gear.
We have 20+ years in business serving Fortune 500 enterprises.

Minimum Qualifications:
- 5+ years of experience with C++ and Linux networking

Preferred Qualifications:
- 12+ years of distributed systems leadership is a bonus
- 14+ years of BGP route-reflector experience preferred
"""
    assert extract_required_years_of_experience(jd) == 5
    res = apply_hard_rules(
        _green_output(90),
        title="Senior Networking Engineer",
        description_text=jd,
        effective_yoe=6,
        yoe_green_max_overage=2,
        yoe_amber_max_overage=4,
    )
    assert res.triggered is False
    assert res.output.flare == "green"
    assert res.output.score == 90

    # Inline preferred cue ignored
    inline_pref = "Requirements:\n- 6+ years of C++\n- 12+ years of kernel design is a nice-to-have"
    assert extract_required_years_of_experience(inline_pref) == 6


def test_yoe_degree_equivalency_tracks_resolve_against_education() -> None:
    masters = [
        EducationEntry(
            degree="M.A.Sc. Electrical and Computer Engineering",
            institution="Pacific Institute",
        )
    ]

    jd_a = "Minimum Qualifications:\n- BS + 10 years, MS + 8 years, or PhD + 5 years"
    assert extract_required_years_of_experience(jd_a, education=masters) == 8
    res_a = apply_hard_rules(
        _green_output(88),
        title="Staff Engineer",
        description_text=jd_a,
        effective_yoe=6,
        yoe_green_max_overage=2,
        yoe_amber_max_overage=4,
        education=masters,
    )
    assert res_a.triggered is False
    assert res_a.output.flare == "green"

    jd_b = "Minimum Qualifications:\n- BS + 12 years or MS + 10 years of experience"
    assert extract_required_years_of_experience(jd_b, education=masters) == 10
    res_b = apply_hard_rules(
        _green_output(88),
        title="Staff Engineer",
        description_text=jd_b,
        effective_yoe=6,
        yoe_green_max_overage=2,
        yoe_amber_max_overage=4,
        education=masters,
    )
    assert res_b.triggered is True
    assert res_b.severity == "amber"
    assert res_b.output.flare == "amber"

    jd_c = "Requirements:\n- 10+ years with a BS, 8+ years with an MS, or 5+ years with a PhD"
    assert extract_required_years_of_experience(jd_c, education=masters) == 8

    # Empty education falls back to lowest listed track conservatively
    assert extract_required_years_of_experience(jd_a, education=[]) == 5


def test_yoe_red_precedence_and_null_effective_yoe() -> None:
    jd_combo = """
Minimum Qualifications:
- 10+ years of software engineering experience
- Active TS/SCI security clearance required
"""
    res_combo = apply_hard_rules(
        _green_output(88),
        title="Staff Engineer",
        description_text=jd_combo,
        work_authorization=WorkAuthorization(has_security_clearance=False),
        effective_yoe=6,
        yoe_green_max_overage=2,
        yoe_amber_max_overage=4,
    )
    assert res_combo.triggered is True
    assert res_combo.severity == "red"
    assert res_combo.output.flare == "red"
    assert res_combo.output.landing_odds == "Skip"
    assert res_combo.output.score <= 35
    assert any("clearance" in d.lower() for d in res_combo.output.dealbreakers)

    # Null effective_yoe skips YoE gating entirely
    res_null = apply_hard_rules(
        _green_output(90),
        title="Principal Engineer",
        description_text="Requirements:\n- 15+ years of software engineering experience",
        effective_yoe=None,
    )
    assert res_null.triggered is False
    assert res_null.output.flare == "green"
    assert res_null.output.score == 90
