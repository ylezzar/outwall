"""Offline unit tests for deterministic ATS career portal URL parsing."""

from __future__ import annotations

import re

import pytest

from outwall.services.company_url_parser import (
    humanize_company_name,
    parse_company_career_url,
    slugify_company_id,
)

_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


@pytest.mark.parametrize(
    ("url", "expected_id", "expected_name", "expected_type", "expected_config", "expected_broad"),
    [
        (
            "https://boards.greenhouse.io/cloudflare",
            "cloudflare",
            "Cloudflare",
            "greenhouse",
            {"board_token": "cloudflare"},
            False,
        ),
        (
            "https://job-boards.greenhouse.io/stripe/jobs/6012346",
            "stripe",
            "Stripe",
            "greenhouse",
            {"board_token": "stripe"},
            False,
        ),
        (
            "boards.greenhouse.io/embed/job_board?for=datadog",
            "datadog",
            "Datadog",
            "greenhouse",
            {"board_token": "datadog"},
            False,
        ),
        (
            "https://jobs.lever.co/palantir/abc-123",
            "palantir",
            "Palantir",
            "lever",
            {"site": "palantir"},
            False,
        ),
        (
            "https://jobs.ashbyhq.com/anthropic/998877",
            "anthropic",
            "Anthropic",
            "ashby",
            {"job_board_name": "anthropic"},
            False,
        ),
        (
            "https://jobs.smartrecruiters.com/AristaNetworks",
            "arista-networks",
            "Arista Networks",
            "smartrecruiters",
            {"company_identifier": "AristaNetworks"},
            False,
        ),
        (
            "https://careers.smartrecruiters.com/Visa/743999001",
            "visa",
            "Visa",
            "smartrecruiters",
            {"company_identifier": "Visa"},
            False,
        ),
        (
            "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite",
            "nvidia",
            "Nvidia",
            "workday",
            {
                "tenant": "nvidia",
                "wd_instance": "wd5",
                "site": "NVIDIAExternalCareerSite",
                "search_text": "",
                "limit": 20,
                "max_pages": 5,
            },
            False,
        ),
        (
            "https://ciena.wd5.myworkdayjobs.com/Careers",
            "ciena",
            "Ciena",
            "workday",
            {
                "tenant": "ciena",
                "wd_instance": "wd5",
                "site": "Careers",
                "search_text": "",
                "limit": 20,
                "max_pages": 5,
            },
            False,
        ),
        (
            "https://acme.wd503.myworkdayjobs.com/careers/job/Toronto/Engineer_R123",
            "acme",
            "Acme",
            "workday",
            {
                "tenant": "acme",
                "wd_instance": "wd503",
                "site": "careers",
                "search_text": "",
                "limit": 20,
                "max_pages": 5,
            },
            False,
        ),
        (
            "https://vhr-genband.wd1.myworkdayjobs.com/en-US/ribboncareers",
            "vhr_genband",
            "Vhr Genband",
            "workday",
            {
                "tenant": "vhr_genband",
                "wd_instance": "wd1",
                "site": "ribboncareers",
                "search_text": "",
                "limit": 20,
                "max_pages": 5,
            },
            False,
        ),
        (
            "https://osv-a10networks.wd503.myworkdayjobs.com/A10CareerSite",
            "osv_a10networks",
            "Osv A10networks",
            "workday",
            {
                "tenant": "osv_a10networks",
                "wd_instance": "wd503",
                "site": "A10CareerSite",
                "search_text": "",
                "limit": 20,
                "max_pages": 5,
            },
            False,
        ),
        (
            "https://wd5.myworkdaysite.com/recruiting/guidewire/external",
            "guidewire",
            "Guidewire",
            "workday",
            {
                "tenant": "guidewire",
                "wd_instance": "wd5",
                "site": "external",
                "host": "wd5.myworkdaysite.com",
                "search_text": "",
                "limit": 20,
                "max_pages": 5,
            },
            False,
        ),
        (
            "https://wd3.myworkdaysite.com/en-US/recruiting/mdlz/External/job/Mondelez_Manager_R123",
            "mdlz",
            "Mdlz",
            "workday",
            {
                "tenant": "mdlz",
                "wd_instance": "wd3",
                "site": "External",
                "host": "wd3.myworkdaysite.com",
                "search_text": "",
                "limit": 20,
                "max_pages": 5,
            },
            False,
        ),
        (
            "https://fa-extu-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/requisitions",
            "extu-saasfaprod1",
            "Extu Saasfaprod1",
            "oracle_recruiting",
            {
                "host": "fa-extu-saasfaprod1.fa.ocs.oraclecloud.com",
                "site_number": "CX_1",
                "search_text": "",
                "limit": 100,
                "max_pages": 5,
            },
            False,
        ),
        (
            "https://edel.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_2001/job/12345",
            "edel",
            "Edel",
            "oracle_recruiting",
            {
                "host": "edel.fa.us2.oraclecloud.com",
                "site_number": "CX_2001",
                "search_text": "",
                "limit": 100,
                "max_pages": 5,
            },
            False,
        ),
        (
            "https://jobs.apple.com/en-ca/search?search=networking",
            "apple",
            "Apple",
            "apple",
            {"locale": "en-ca", "queries": ["networking"], "max_pages": 3},
            True,
        ),
        (
            "https://jobs.apple.com",
            "apple",
            "Apple",
            "apple",
            {"locale": "en-us", "queries": ["systems"], "max_pages": 3},
            True,
        ),
        (
            "https://www.amazon.jobs/en/search?base_query=systems+engineer",
            "amazon",
            "Amazon",
            "amazon",
            {"query": "systems engineer", "max_pages": 3, "result_limit": 100},
            True,
        ),
        (
            "https://amazon.jobs",
            "amazon",
            "Amazon",
            "amazon",
            {"query": "", "max_pages": 3, "result_limit": 100},
            True,
        ),
        (
            "https://ats.rippling.com/todyl-inc/jobs/8c9ac053-92b6-4dab-80b0-3363180f19c2",
            "todyl-inc",
            "Todyl Inc",
            "rippling",
            {"slug": "todyl-inc"},
            False,
        ),
        (
            "https://recruiting2.ultipro.com/PRO1053PROC/JobBoard/d6eed263-4950-420d-b9f8-5b1a441c931e/?q=",
            "pro1053-proc",
            "Pro1053 PROC",
            "ukg_pro",
            {
                "host": "recruiting2.ultipro.com",
                "tenant": "PRO1053PROC",
                "board_id": "d6eed263-4950-420d-b9f8-5b1a441c931e",
                "search_text": "",
                "limit": 50,
                "max_pages": 5,
            },
            False,
        ),
        (
            "https://careers.google.com/jobs/results/",
            "google",
            "Google",
            "google_careers",
            {"query": "", "employer": "", "max_jobs": 500},
            True,
        ),
        (
            "https://www.google.com/about/careers/applications/jobs/results/",
            "google",
            "Google",
            "google_careers",
            {"query": "", "employer": "", "max_jobs": 500},
            True,
        ),
    ],
)
def test_parse_company_career_url_supported_formats(
    url: str,
    expected_id: str,
    expected_name: str,
    expected_type: str,
    expected_config: dict,
    expected_broad: bool,
) -> None:
    draft = parse_company_career_url(url)
    assert draft.id == expected_id
    assert _ID_PATTERN.match(draft.id)
    assert draft.name == expected_name
    assert draft.connector_type == expected_type
    assert draft.connector_config_json == expected_config
    assert draft.broad_portal is expected_broad


@pytest.mark.parametrize(
    ("invalid_url", "expected_fragment"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("javascript:alert(1)", "scheme"),
        ("ftp://boards.greenhouse.io/cloudflare", "scheme"),
        ("https://example.com/careers", "Unsupported career URL host"),
        ("https://boards.greenhouse.io/", "board token"),
        ("https://boards.greenhouse.io/embed/job_board", "board token"),
        ("https://jobs.lever.co/", "site slug"),
        ("https://jobs.ashbyhq.com/", "job board name"),
        ("https://jobs.smartrecruiters.com/", "company identifier"),
        ("https://nvidia.wd5.myworkdayjobs.com/", "career site path"),
        ("https://nvidia.wd5.myworkdayjobs.com/en-US/", "missing the career site"),
        ("https://wd5.myworkdaysite.com/recruiting", "myworkdaysite"),
        ("https://wd5.myworkdaysite.com/recruiting/guidewire", "myworkdaysite"),
        ("https://wd5.myworkdaysite.com/careers/guidewire/external", "myworkdaysite"),
        (
            "https://fa-extu-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/requisitions",
            "sites/<site_number>",
        ),
        ("https://ats.rippling.com/", "board slug"),
        ("https://recruiting2.ultipro.com/PRO1053PROC", "JobBoard"),
        ("https://recruiting2.ultipro.com/PRO1053PROC/JobBoard", "JobBoard"),
    ],
)
def test_parse_company_career_url_rejects_invalid_or_unsupported(
    invalid_url: str, expected_fragment: str
) -> None:
    with pytest.raises(ValueError, match=expected_fragment):
        parse_company_career_url(invalid_url)


def test_slug_and_name_helpers() -> None:
    assert slugify_company_id("  ___My_Cool--Company!! ") == "my_cool-company"
    assert humanize_company_name("arista_networks") == "Arista Networks"
    assert humanize_company_name("IBMCloud") == "IBM Cloud"
