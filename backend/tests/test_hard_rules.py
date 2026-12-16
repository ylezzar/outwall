"""Unit tests for deterministic hard-rule Red Flare enforcement."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from outwall.schemas import (
    FlareScoreOutput,
    NonExperienceGuardrail,
    WorkAuthorization,
)
from outwall.scoring.hard_rules import apply_hard_rules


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
