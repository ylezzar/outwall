"""Comprehensive unit tests for territory matching, keyword scoring, and salary parsing."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.filtering import (
    FilterConfig,
    check_title_exclusion,
    evaluate_full_job,
    evaluate_pre_detail,
    evaluate_salary_floor,
    extract_salary,
    filter_config_from_defaults,
    is_placeholder_location,
    match_territories,
    score_keywords,
)
from outwall.models import Territory
from outwall.seed import seed_defaults


def _load_territories(db_session: Session) -> list[Territory]:
    seed_defaults(db_session)
    return list(
        db_session.scalars(
            select(Territory)
            .where(Territory.user_id == "local-default")
            .order_by(Territory.priority)
        ).all()
    )


def test_vancouver_bc_vs_vancouver_wa_disambiguation(db_session: Session) -> None:
    territories = _load_territories(db_session)

    bc_match = match_territories(["Vancouver, BC, Canada"], "Vancouver, BC, Canada", territories)
    assert bc_match.matched_territory is not None
    assert bc_match.matched_territory.slug == "vancouver_bc"
    assert [t.slug for t in bc_match.matched_territories] == ["vancouver_bc"]

    wa_match = match_territories(["Vancouver, WA, USA"], "Vancouver, WA, USA", territories)
    assert wa_match.matched_territory is not None
    assert wa_match.matched_territory.slug == "washington_us"
    assert [t.slug for t in wa_match.matched_territories] == ["washington_us"]

    bare_match = match_territories(["Vancouver"], "Vancouver", territories)
    assert bare_match.matched_territory is None


def test_washington_dc_is_excluded_from_washington_state(db_session: Session) -> None:
    territories = _load_territories(db_session)

    for loc in ("Washington, DC", "Washington, D.C.", "District of Columbia"):
        result = match_territories([loc], loc, territories)
        assert result.matched_territory is None
        assert result.matched_territories == []


def test_priority_ordering_for_multi_location_postings(db_session: Session) -> None:
    territories = _load_territories(db_session)

    result = match_territories(
        ["San Diego, CA", "Sunnyvale, CA"],
        "San Diego, CA | Sunnyvale, CA",
        territories,
    )
    assert result.matched_territory is not None
    assert result.matched_territory.slug == "bay_area"
    assert [t.slug for t in result.matched_territories] == ["bay_area", "san_diego"]


def test_workday_placeholder_location_defers_rejection(db_session: Session) -> None:
    territories = _load_territories(db_session)
    cfg = filter_config_from_defaults()

    assert is_placeholder_location(["3 Locations"], "3 Locations") is True
    assert is_placeholder_location(["Multiple Locations"], "Multiple Locations") is True
    assert is_placeholder_location(["Seattle, WA"], "Seattle, WA") is False

    pre = evaluate_pre_detail(
        title="Senior Networking Systems Architect",
        team="Architecture",
        locations=["3 Locations"],
        location_raw="3 Locations",
        territories=territories,
        filter_config=cfg,
    )
    assert pre.passed is True
    assert pre.deferred_placeholder is True

    # Resolved to non-target locations -> rejected as filtered_location
    rejected = evaluate_full_job(
        title="Principal DPDK Kernel Engineer",
        team=None,
        locations=["US, TX, Austin", "US, NC, Durham"],
        location_raw="US, TX, Austin | US, NC, Durham",
        description_text="DPDK C++ kernel",
        salary_raw_hint=None,
        broad_portal=True,
        territories=territories,
        filter_config=cfg,
    )
    assert rejected.triage_status == "filtered_location"


def test_boundary_aware_title_exclusions() -> None:
    cfg = filter_config_from_defaults()

    assert (
        check_title_exclusion(
            "Senior Network Management Engineer",
            "Cloud Infrastructure",
            cfg.excluded_title_keywords,
            cfg.excluded_team_keywords,
        )
        is None
    )
    assert (
        check_title_exclusion(
            "Engineering Manager, Core Networking",
            "Core",
            cfg.excluded_title_keywords,
            cfg.excluded_team_keywords,
        )
        == "excluded_title:manager"
    )
    assert (
        check_title_exclusion(
            "Systems Engineer",
            "Apple Store Retail",
            cfg.excluded_title_keywords,
            cfg.excluded_team_keywords,
        )
        == "excluded_team:retail"
    )


def test_special_symbol_keywords_and_broad_portal_threshold(db_session: Session) -> None:
    territories = _load_territories(db_session)
    cfg = filter_config_from_defaults()

    score, matched = score_keywords(
        title="5G Systems Engineer",
        description="Strong C++17, C/C++, DPDK, and eBPF experience required.",
        team=None,
        positive_keywords=cfg.positive_keywords,
    )
    assert "c++" in matched
    assert "dpdk" in matched
    assert "ebpf" in matched
    assert "5g" in matched
    assert score >= 12

    low_signal = evaluate_full_job(
        title="Backend Engineer",
        team="Core",
        locations=["Seattle, WA"],
        location_raw="Seattle, WA",
        description_text="Build python web services.",
        salary_raw_hint=None,
        broad_portal=True,
        territories=territories,
        filter_config=FilterConfig(
            excluded_title_keywords=cfg.excluded_title_keywords,
            excluded_team_keywords=cfg.excluded_team_keywords,
            positive_keywords=cfg.positive_keywords,
            broad_portal_min_pre_score=3,
        ),
    )
    assert low_signal.triage_status == "filtered_keywords"


def test_multi_format_salary_extraction_and_ignores() -> None:
    apple_sal = extract_salary("The base pay range is between $150,400 and $277,600 annually.")
    assert (apple_sal.salary_min, apple_sal.salary_max, apple_sal.salary_currency) == (
        150400,
        277600,
        "USD",
    )

    nv_sal = extract_salary("Base salary range: 157,500 USD – 299,000 USD.")
    assert (nv_sal.salary_min, nv_sal.salary_max, nv_sal.salary_currency) == (
        157500,
        299000,
        "USD",
    )

    ca_sal = extract_salary("Vancouver range: CA$155,000–$195,000.")
    assert (ca_sal.salary_min, ca_sal.salary_max, ca_sal.salary_currency) == (
        155000,
        195000,
        "CAD",
    )

    k_sal = extract_salary("Total base compensation: $160k - $210k.")
    assert (k_sal.salary_min, k_sal.salary_max, k_sal.salary_currency) == (
        160000,
        210000,
        "USD",
    )

    hourly = extract_salary("Contractor rate: $55/hr - $75/hr.")
    assert hourly.salary_min is None and hourly.salary_max is None

    revenue = extract_salary("Our business generated $400,000,000 in revenue last year.")
    assert revenue.salary_min is None and revenue.salary_max is None


def test_salary_floor_evaluation_policy_and_currency_parity() -> None:
    floor = 165_000

    assert evaluate_salary_floor(110_000, 130_000, "USD", floor, "USD") == "below_floor"
    assert evaluate_salary_floor(150_400, 277_600, "USD", floor, "USD") == "straddles_floor"
    assert evaluate_salary_floor(184_700, 324_800, "USD", floor, "USD") == "meets_floor"
    assert evaluate_salary_floor(None, None, None, floor, "USD") == "unlisted"

    # CAD 155,000 - 195,000 converted at 1.38 = USD 112,319 - 141,304 -> below USD 165,000 floor
    assert (
        evaluate_salary_floor(155_000, 195_000, "CAD", 165_000, "USD", usd_to_cad=1.38)
        == "below_floor"
    )
    # USD 150,000 - 200,000 converted at 1.38 = CAD 207,000 - 276,000 -> meets CAD 155,000 floor
    assert (
        evaluate_salary_floor(150_000, 200_000, "USD", 155_000, "CAD", usd_to_cad=1.38)
        == "meets_floor"
    )


# ---------------------------------------------------------------------------
# Slice 10: remote_only territory matching
# ---------------------------------------------------------------------------


def test_remote_only_canada_matches_inline_remote_variants(db_session: Session) -> None:
    territories = _load_territories(db_session)
    variants = [
        "Remote - Canada",
        "Canada (Remote)",
        "Remote (US/Canada)",
        "Remote - North America (US & Canada)",
        "Remote, Ontario, Canada",
        "Remote - CAN",
        "Virtual Location - Canada",
    ]
    for loc in variants:
        result = match_territories([loc], loc, territories)
        slugs = [t.slug for t in result.matched_territories]
        assert "remote_canada" in slugs, loc

    only_remote = match_territories(["Remote - Canada"], "Remote - Canada", territories)
    assert [t.slug for t in only_remote.matched_territories] == ["remote_canada"]


def test_remote_only_canada_structured_and_standalone_remote_context(
    db_session: Session,
) -> None:
    territories = _load_territories(db_session)

    structured = match_territories(
        ["Canada"], "Canada", territories, workplace_type="remote"
    )
    assert [t.slug for t in structured.matched_territories] == ["remote_canada"]

    standalone = match_territories(["Remote", "Canada"], "Remote | Canada", territories)
    assert [t.slug for t in standalone.matched_territories] == ["remote_canada"]

    onsite_standalone = match_territories(
        ["Remote", "Canada"], "Remote | Canada", territories, workplace_type="onsite"
    )
    assert onsite_standalone.matched_territories == []

    hybrid_structured = match_territories(
        ["Canada"], "Canada", territories, workplace_type="hybrid"
    )
    assert hybrid_structured.matched_territories == []


def test_remote_only_us_matches_inline_remote_variants(db_session: Session) -> None:
    territories = _load_territories(db_session)
    variants = [
        "Remote - US",
        "US Remote",
        "United States (Remote)",
        "Remote - USA",
        "Remote - U.S.",
        "Remote - U.S.A.",
        "Remote (US/Canada)",
        "Remote - North America (US only)",
        "Virtual Location - United States",
    ]
    for loc in variants:
        result = match_territories([loc], loc, territories)
        slugs = [t.slug for t in result.matched_territories]
        assert "remote_us" in slugs, loc

    only_remote = match_territories(["Remote - US"], "Remote - US", territories)
    assert [t.slug for t in only_remote.matched_territories] == ["remote_us"]

    shared = match_territories(
        ["Remote (US/Canada)"], "Remote (US/Canada)", territories
    )
    assert [t.slug for t in shared.matched_territories] == [
        "remote_canada",
        "remote_us",
    ]


def test_remote_only_us_structured_and_standalone_remote_context(
    db_session: Session,
) -> None:
    territories = _load_territories(db_session)

    structured = match_territories(
        ["United States"], "United States", territories, workplace_type="remote"
    )
    assert [t.slug for t in structured.matched_territories] == ["remote_us"]

    standalone = match_territories(
        ["Remote", "USA"], "Remote | USA", territories
    )
    assert [t.slug for t in standalone.matched_territories] == ["remote_us"]

    onsite_standalone = match_territories(
        ["Remote", "USA"], "Remote | USA", territories, workplace_type="onsite"
    )
    assert onsite_standalone.matched_territories == []

    hybrid_structured = match_territories(
        ["United States"], "United States", territories, workplace_type="hybrid"
    )
    assert hybrid_structured.matched_territories == []


def test_remote_only_us_rejects_onsite_hybrid_and_non_us_remote_jobs(
    db_session: Session,
) -> None:
    territories = _load_territories(db_session)
    cases = [
        ("Austin, TX, USA", None),
        ("Austin, TX, USA", "onsite"),
        ("Hybrid - United States", None),
        ("United States", "hybrid"),
        ("Remote - Canada", None),
        ("Toronto, ON, Canada (Remote)", None),
        ("Remote - CAN", None),
        ("Montreal, QC, Canada", "remote"),
    ]
    for loc, workplace_type in cases:
        result = match_territories([loc], loc, territories, workplace_type=workplace_type)
        slugs = [t.slug for t in result.matched_territories]
        assert "remote_us" not in slugs, (loc, workplace_type)


def test_remote_only_us_priority_tie_breaking_prefers_regional_city(
    db_session: Session,
) -> None:
    territories = _load_territories(db_session)
    result = match_territories(
        ["New York, NY, USA (Remote)"], "New York, NY, USA (Remote)", territories
    )
    assert result.matched_territory is not None
    assert result.matched_territory.slug == "new_york"
    assert [t.slug for t in result.matched_territories] == ["new_york", "remote_us"]


def test_remote_only_us_and_canada_do_not_leak_across_mixed_tokens(
    db_session: Session,
) -> None:
    territories = _load_territories(db_session)
    result = match_territories(
        ["Remote - US", "Montreal, QC, Canada"],
        "Remote - US | Montreal, QC, Canada",
        territories,
    )
    slugs = [t.slug for t in result.matched_territories]
    assert slugs == ["remote_us"]
    assert "remote_canada" not in slugs


def test_remote_only_canada_rejects_onsite_hybrid_and_false_positives(
    db_session: Session,
) -> None:
    territories = _load_territories(db_session)
    cases = [
        ("Montreal, QC, Canada", None),
        ("Montreal, QC, Canada", "onsite"),
        ("Hybrid - Canada", None),
        ("Canada", "hybrid"),
        ("Remote - CA", None),
        ("Remote (Candidates can be based in US)", None),
        ("Remote - US", None),
        ("New York, NY, USA (Remote)", None),
    ]
    for loc, workplace_type in cases:
        result = match_territories([loc], loc, territories, workplace_type=workplace_type)
        slugs = [t.slug for t in result.matched_territories]
        assert "remote_canada" not in slugs, (loc, workplace_type)


def test_remote_only_canada_rejects_mixed_locations_without_cross_token_leak(
    db_session: Session,
) -> None:
    territories = _load_territories(db_session)
    result = match_territories(
        ["Remote - US", "Montreal, QC, Canada"],
        "Remote - US | Montreal, QC, Canada",
        territories,
    )
    assert "remote_canada" not in [t.slug for t in result.matched_territories]


def test_remote_only_priority_tie_breaking_prefers_regional_city(
    db_session: Session,
) -> None:
    territories = _load_territories(db_session)
    result = match_territories(
        ["Toronto, ON, Canada (Remote)"], "Toronto, ON, Canada (Remote)", territories
    )
    assert result.matched_territory is not None
    assert result.matched_territory.slug == "toronto_on"
    assert [t.slug for t in result.matched_territories] == ["toronto_on", "remote_canada"]


def test_non_remote_territories_preserve_behavior_regardless_of_workplace_type(
    db_session: Session,
) -> None:
    territories = _load_territories(db_session)
    for workplace_type in (None, "hybrid", "onsite"):
        result = match_territories(
            ["Vancouver, BC, Canada"],
            "Vancouver, BC, Canada",
            territories,
            workplace_type=workplace_type,
        )
        assert result.matched_territory is not None
        assert result.matched_territory.slug == "vancouver_bc"
        assert [t.slug for t in result.matched_territories] == ["vancouver_bc"]

    # Structured remote context can additionally match remote_canada while the
    # regional territory stays the primary match by priority.
    remote = match_territories(
        ["Vancouver, BC, Canada"],
        "Vancouver, BC, Canada",
        territories,
        workplace_type="remote",
    )
    assert remote.matched_territory is not None
    assert remote.matched_territory.slug == "vancouver_bc"
    assert [t.slug for t in remote.matched_territories] == [
        "vancouver_bc",
        "remote_canada",
    ]

    onsite = match_territories(
        ["Toronto, ON (Hybrid)"],
        "Toronto, ON (Hybrid)",
        territories,
        workplace_type="hybrid",
    )
    assert onsite.matched_territory is not None
    assert onsite.matched_territory.slug == "toronto_on"


def test_pipeline_threads_workplace_type_into_remote_only_matching(
    db_session: Session,
) -> None:
    territories = _load_territories(db_session)
    cfg = filter_config_from_defaults()

    rejected = evaluate_pre_detail(
        title="Principal DPDK Kernel Engineer",
        team=None,
        locations=["Canada"],
        location_raw="Canada",
        territories=territories,
        filter_config=cfg,
    )
    assert rejected.passed is False
    assert rejected.triage_status == "filtered_location"

    accepted = evaluate_pre_detail(
        title="Principal DPDK Kernel Engineer",
        team=None,
        locations=["Canada"],
        location_raw="Canada",
        territories=territories,
        filter_config=cfg,
        workplace_type="remote",
    )
    assert accepted.passed is True
    assert accepted.territory_match.matched_territory is not None
    assert accepted.territory_match.matched_territory.slug == "remote_canada"

    full = evaluate_full_job(
        title="Principal DPDK Kernel Engineer",
        team=None,
        locations=["Canada"],
        location_raw="Canada",
        description_text="DPDK C++ Linux kernel packet processing.",
        salary_raw_hint=None,
        broad_portal=False,
        territories=territories,
        filter_config=cfg,
        workplace_type="remote",
    )
    assert full.triage_status == "pending_flare"
    assert full.matched_territory is not None
    assert full.matched_territory.slug == "remote_canada"
    assert full.matched_territory_slugs == ["remote_canada"]
    assert full.salary_status == "unlisted"
