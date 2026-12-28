"""Offline fixture tests for all 14 public ATS connectors and PoliteHttpClient."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

import outwall.connectors.workday as workday_module
from outwall.connectors import (
    CONNECTOR_REGISTRY,
    CircuitOpenError,
    ConnectorError,
    PoliteHttpClient,
    PortalChallengeError,
    RateLimitError,
    UnsupportedConnectorError,
    WorkdayConnector,
    get_connector,
    supported_connector_types,
)

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "connectors"
_BACKEND_DIR = Path(__file__).resolve().parents[1]


def _load_json(filename: str) -> Any:
    return json.loads((_FIXTURES / filename).read_text(encoding="utf-8"))


def _load_default_company(company_id: str) -> dict[str, Any]:
    defaults = json.loads(
        (_BACKEND_DIR / "seed" / "defaults.json").read_text(encoding="utf-8")
    )
    companies = {company["id"]: company for company in defaults["companies"]}
    return companies[company_id]


def _make_mock_client(handler: Any, *, max_retries: int = 2) -> PoliteHttpClient:
    return PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        max_retries=max_retries,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )


def test_registry_lists_all_connectors() -> None:
    assert supported_connector_types() == [
        "amazon",
        "apple",
        "ashby",
        "comeet",
        "eightfold",
        "google_careers",
        "greenhouse",
        "lever",
        "oracle_recruiting",
        "rippling",
        "serpapi_google_jobs",
        "smartrecruiters",
        "ukg_pro",
        "workday",
    ]
    assert set(CONNECTOR_REGISTRY.keys()) == set(supported_connector_types())

    client = _make_mock_client(lambda req: httpx.Response(200, json={}))
    try:
        with pytest.raises(UnsupportedConnectorError):
            get_connector("unknown_ats", "broken", {}, client)
    finally:
        client.close()


def test_apple_connector_merges_duplicate_positions_and_extracts_pay_footer() -> None:
    search_payload = _load_json("apple_search.json")
    detail_payload = _load_json("apple_detail.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/search":
            body = json.loads(request.content.decode("utf-8"))
            if body.get("page") == 1:
                return httpx.Response(200, json=search_payload)
            return httpx.Response(200, json={"res": {"searchResults": []}})
        if request.url.path == "/api/v1/jobDetails/200581001":
            return httpx.Response(200, json=detail_payload)
        return httpx.Response(404, json={"error": "not found"})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "apple",
            "apple",
            {"locale": "en-us", "queries": ["systems"], "max_pages": 2},
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 4

        jobs = connector.list_jobs()
        assert len(jobs) == 3  # 200581001 merged from 2 rows into 1

        merged_job = next(j for j in jobs if j.external_id == "200581001")
        assert merged_job.locations == [
            "San Diego, CA, United States",
            "Sunnyvale, CA, United States",
        ]
        assert merged_job.team == "Wireless Technologies"

        detailed = connector.fetch_detail(merged_job)
        assert detailed.detail_fetched is True
        assert detailed.description_text is not None
        assert "Pay & Benefits" in detailed.description_text
        assert "between $150,400 and $277,600" in detailed.description_text
    finally:
        client.close()


def test_amazon_connector_parses_mixed_locations_and_detail() -> None:
    search_payload = _load_json("amazon_search.json")
    detail_payload = _load_json("amazon_detail.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/en/search.json":
            return httpx.Response(200, json=search_payload)
        if request.url.path == "/en/jobs/2841902.json":
            return httpx.Response(200, json=detail_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector("amazon", "amazon", {"max_pages": 1}, client)
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 2

        jobs = connector.list_jobs()
        assert len(jobs) == 2

        ebpf_job = jobs[0]
        assert ebpf_job.locations == ["Seattle, WA, United States", "US, WA, Bellevue"]
        assert ebpf_job.detail_fetched is True
        assert "$184,700 - $324,800" in (ebpf_job.description_text or "")

        embedded_job = jobs[1]
        assert embedded_job.detail_fetched is False
        detailed = connector.fetch_detail(embedded_job)
        assert detailed.detail_fetched is True
        assert "CA$155,000–$195,000" in (detailed.description_text or "")
    finally:
        client.close()


def test_workday_connector_resolves_placeholder_locations_on_detail() -> None:
    list_payload = _load_json("workday_list.json")
    detail_payload = _load_json("workday_detail.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json=list_payload)
        if "JR1988101" in request.url.path:
            return httpx.Response(200, json=detail_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "workday",
            "nvidia",
            {
                "tenant": "nvidia",
                "wd_instance": "wd5",
                "site": "NVIDIAExternalCareerSite",
                "limit": 20,
                "max_pages": 1,
            },
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 3

        jobs = connector.list_jobs()
        assert len(jobs) == 3
        placeholder_job = jobs[0]
        assert placeholder_job.external_id == "JR1988101"
        assert placeholder_job.location_raw == "3 Locations"

        detailed = connector.fetch_detail(placeholder_job)
        assert detailed.locations == ["US, CA, Santa Clara", "US, WA, Redmond", "US, TX, Austin"]
        assert "157,500 USD – 299,000 USD" in (detailed.description_text or "")
    finally:
        client.close()


def test_workday_connector_clamps_limit_to_20() -> None:
    seen_limits: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/jobs"):
            body = json.loads(request.content.decode("utf-8"))
            seen_limits.append(body["limit"])
            return httpx.Response(200, json={"total": 0, "jobPostings": []})
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "workday",
            "ciena",
            {
                "tenant": "ciena",
                "wd_instance": "wd5",
                "site": "Careers",
                "limit": 50,
                "max_pages": 5,
            },
            client,
        )
        assert connector.list_jobs() == []
        assert seen_limits == [20]
    finally:
        client.close()


def test_greenhouse_connector_decodes_double_escaped_html_and_detail() -> None:
    list_payload = _load_json("greenhouse_list.json")
    detail_payload = _load_json("greenhouse_detail.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/boards/cloudflare/jobs":
            return httpx.Response(200, json=list_payload)
        if request.url.path == "/v1/boards/cloudflare/jobs/6012346":
            return httpx.Response(200, json=detail_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "greenhouse", "cloudflare", {"board_token": "cloudflare"}, client
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 2

        jobs = connector.list_jobs()
        assert len(jobs) == 2
        assert "San Francisco, CA" in jobs[0].locations
        assert "Austin, TX" in jobs[0].locations
        assert "<p>" not in (jobs[0].description_text or "")
        assert "$180,000 - $245,000 USD" in (jobs[0].description_text or "")

        detail_job = connector.fetch_detail(jobs[1])
        assert detail_job.detail_fetched is True
        assert "CA$165,000 - CA$215,000" in (detail_job.description_text or "")
    finally:
        client.close()


def test_lever_connector_parses_locations_and_salary_range() -> None:
    list_payload = _load_json("lever_list.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v0/postings/palantir":
            return httpx.Response(200, json=list_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector("lever", "palantir", {"site": "palantir"}, client)
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 1

        jobs = connector.list_jobs()
        assert len(jobs) == 1
        assert jobs[0].locations == ["New York, NY", "Washington, DC"]
        assert jobs[0].salary_raw == "$185,000 - $240,000 USD"
        assert "$185,000 - $240,000 USD" in (jobs[0].description_text or "")
    finally:
        client.close()


def test_ashby_connector_parses_secondary_locations_and_compensation() -> None:
    list_payload = _load_json("ashby_list.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/posting-api/job-board/anthropic":
            return httpx.Response(200, json=list_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector("ashby", "anthropic", {"job_board_name": "anthropic"}, client)
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 1

        jobs = connector.list_jobs()
        assert len(jobs) == 1
        assert jobs[0].locations == ["San Francisco, CA", "Seattle, WA"]
        assert "$240,000 - $340,000" in (jobs[0].description_text or "")
        assert connector.fetch_detail(jobs[0]).detail_fetched is True
    finally:
        client.close()


def test_smartrecruiters_connector_lists_and_fetches_sections() -> None:
    list_payload = _load_json("smartrecruiters_list.json")
    detail_payload = _load_json("smartrecruiters_detail.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/companies/AristaNetworks/postings":
            return httpx.Response(200, json=list_payload)
        if request.url.path == "/v1/companies/AristaNetworks/postings/7440001001":
            return httpx.Response(200, json=detail_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "smartrecruiters", "arista", {"company_identifier": "AristaNetworks"}, client
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 1

        jobs = connector.list_jobs()
        assert len(jobs) == 1
        assert jobs[0].locations == ["Vancouver, BC, Canada"]

        detailed = connector.fetch_detail(jobs[0])
        assert detailed.detail_fetched is True
        assert detailed.url == "https://jobs.smartrecruiters.com/AristaNetworks/7440001001"
        assert "CA$170,000 - CA$225,000" in (detailed.description_text or "")
        assert "C++17" in (detailed.description_text or "")
    finally:
        client.close()


def test_http_client_fails_fast_on_403_and_retries_503() -> None:
    calls_403 = 0

    def handler_403(_req: httpx.Request) -> httpx.Response:
        nonlocal calls_403
        calls_403 += 1
        return httpx.Response(403, text="Forbidden")

    client_403 = _make_mock_client(handler_403, max_retries=3)
    try:
        with pytest.raises(ConnectorError, match="HTTP 403"):
            client_403.get_json("https://example.test/blocked")
        assert calls_403 == 1
    finally:
        client_403.close()

    calls_503 = 0

    def handler_503(_req: httpx.Request) -> httpx.Response:
        nonlocal calls_503
        calls_503 += 1
        if calls_503 < 3:
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(200, json={"ok": True})

    client_503 = _make_mock_client(handler_503, max_retries=3)
    try:
        result = client_503.get_json("https://example.test/flaky")
        assert result == {"ok": True}
        assert calls_503 == 3
    finally:
        client_503.close()


def test_http_client_paces_shared_workday_domain_and_respects_retry_after() -> None:
    now = 100.0
    sleeps: list[float] = []

    def fake_monotonic() -> float:
        return now

    def fake_sleep(seconds: float) -> None:
        nonlocal now
        sleeps.append(seconds)
        now += seconds

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if request.url.host == "cisco.wd5.myworkdayjobs.com" and calls == 2:
            return httpx.Response(429, headers={"Retry-After": "4"})
        return httpx.Response(200, json={"total": 1, "jobPostings": []})

    client = PoliteHttpClient(
        min_interval_seconds=0.25,
        workday_min_interval_seconds=1.5,
        max_retries=2,
        backoff_base_seconds=0.5,
        sleep_fn=fake_sleep,
        monotonic_fn=fake_monotonic,
        transport=httpx.MockTransport(handler),
    )
    try:
        client.post_json(
            "https://ciena.wd5.myworkdayjobs.com/wday/cxs/ciena/Careers/jobs",
            json_body={},
        )
        client.post_json(
            "https://cisco.wd5.myworkdayjobs.com/wday/cxs/cisco/Cisco_Careers/jobs",
            json_body={},
        )
        # Subdomains share 1.5s Workday interval; second call hits 429 Retry-After: 4s
        assert sleeps == [1.5, 4.0]
        assert calls == 3
    finally:
        client.close()


def test_workday_check_fails_fast_on_429_without_retry_amplification() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, text="Too Many Requests")

    client = _make_mock_client(handler, max_retries=3)
    try:
        connector = get_connector(
            "workday",
            "ciena",
            {"tenant": "ciena", "wd_instance": "wd5", "site": "Careers"},
            client,
        )
        health = connector.check()
        assert health.ok is False
        assert "HTTP 429" in (health.error or "")
        assert calls == 1
    finally:
        client.close()


def test_http_client_paces_myworkdaysite_in_shared_workday_bucket() -> None:
    now = 100.0
    sleeps: list[float] = []

    def fake_monotonic() -> float:
        return now

    def fake_sleep(seconds: float) -> None:
        nonlocal now
        sleeps.append(seconds)
        now += seconds

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    client = PoliteHttpClient(
        min_interval_seconds=0.25,
        workday_min_interval_seconds=1.5,
        max_retries=1,
        backoff_base_seconds=0.0,
        sleep_fn=fake_sleep,
        monotonic_fn=fake_monotonic,
        transport=httpx.MockTransport(handler),
    )
    try:
        client.get_json("https://wd3.myworkdaysite.com/wday/cxs/mdlz/External/jobs")
        client.get_json("https://wd5.myworkdaysite.com/wday/cxs/guidewire/external/jobs")
        assert sleeps == [1.5]
    finally:
        client.close()


def test_http_client_isolates_cookies_across_requests() -> None:
    seen_cookie_headers: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_cookie_headers.append(request.headers.get("cookie"))
        return httpx.Response(
            200,
            json={"ok": True},
            headers=[
                ("Set-Cookie", "__cf_bm=abc123; Path=/; HttpOnly; Secure"),
                ("Set-Cookie", "_cfuvid=xyz789; Path=/; HttpOnly; Secure"),
                ("Set-Cookie", "PLAY_SESSION=sess1; Path=/; HttpOnly; Secure"),
            ],
        )

    client = _make_mock_client(handler)
    try:
        client.get_json("https://ciena.wd5.myworkdayjobs.com/wday/cxs/ciena/Careers/job/1")
        client.get_json("https://ciena.wd5.myworkdayjobs.com/wday/cxs/ciena/Careers/job/2")
        assert seen_cookie_headers == [None, None]
        assert len(client._client.cookies) == 0
    finally:
        client.close()


@pytest.mark.parametrize("status_code", [429, 403])
def test_http_client_fails_fast_on_cloudflare_challenge(status_code: int) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            status_code,
            text="<html>challenge</html>",
            headers={"cf-mitigated": "challenge", "content-type": "text/html"},
        )

    client = _make_mock_client(handler, max_retries=3)
    try:
        with pytest.raises(PortalChallengeError, match="cf-mitigated: challenge"):
            client.post_json(
                "https://bb.wd3.myworkdayjobs.com/wday/cxs/bb/BlackBerry/jobs",
                json_body={},
                retry_429=True,
            )
        assert calls == 1
    finally:
        client.close()


def test_http_client_two_tier_workday_circuit_breaker_and_probe_recovery() -> None:
    now = 1000.0
    requests_seen: list[str] = []
    fail_hosts = {"bb.wd3.myworkdayjobs.com", "broadcom.wd1.myworkdayjobs.com"}

    def fake_monotonic() -> float:
        return now

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request.url.host)
        if request.url.host in fail_hosts:
            return httpx.Response(
                429,
                text="<html>challenge</html>",
                headers={"cf-mitigated": "challenge"},
            )
        return httpx.Response(200, json={"total": 1, "jobPostings": []})

    client = PoliteHttpClient(
        min_interval_seconds=0.0,
        workday_min_interval_seconds=0.0,
        workday_cooldown_seconds=900.0,
        workday_circuit_threshold=2,
        max_retries=3,
        backoff_base_seconds=0.0,
        sleep_fn=lambda _s: None,
        monotonic_fn=fake_monotonic,
        transport=httpx.MockTransport(handler),
    )
    try:
        # Tier 1: bb.wd3 fails -> enters per-host cooldown, ciena.wd5 still succeeds
        with pytest.raises(PortalChallengeError):
            client.post_json(
                "https://bb.wd3.myworkdayjobs.com/wday/cxs/bb/BlackBerry/jobs",
                json_body={},
                retry_429=False,
            )
        res = client.post_json(
            "https://ciena.wd5.myworkdayjobs.com/wday/cxs/ciena/Careers/jobs",
            json_body={},
            retry_429=False,
        )
        assert res == {"total": 1, "jobPostings": []}

        # Re-hitting bb.wd3 within cooldown raises CircuitOpenError with 0 network calls
        with pytest.raises(CircuitOpenError, match="Host cooldown active"):
            client.post_json(
                "https://bb.wd3.myworkdayjobs.com/wday/cxs/bb/BlackBerry/jobs",
                json_body={},
                retry_429=False,
            )
        assert requests_seen == [
            "bb.wd3.myworkdayjobs.com",
            "ciena.wd5.myworkdayjobs.com",
        ]

        # Tier 2: 2nd distinct Workday host fails -> shared myworkdayjobs.com circuit opens
        with pytest.raises(PortalChallengeError):
            client.post_json(
                "https://broadcom.wd1.myworkdayjobs.com/wday/cxs/broadcom/External_Career/jobs",
                json_body={},
                retry_429=False,
            )
        with pytest.raises(CircuitOpenError, match="Circuit open for myworkdayjobs.com"):
            client.post_json(
                "https://ciena.wd5.myworkdayjobs.com/wday/cxs/ciena/Careers/jobs",
                json_body={},
                retry_429=False,
            )
        # Non-Workday portal remains unaffected
        gh = client.get_json("https://boards-api.greenhouse.io/v1/boards/cloudflare/jobs")
        assert gh == {"total": 1, "jobPostings": []}
        assert len(requests_seen) == 4  # no call sent for ciena while circuit open

        # Explicit probe bypasses open circuit and recovers host on 200 OK
        fail_hosts.remove("broadcom.wd1.myworkdayjobs.com")
        probe = client.post_json(
            "https://broadcom.wd1.myworkdayjobs.com/wday/cxs/broadcom/External_Career/jobs",
            json_body={},
            retry_429=False,
            bypass_circuit=True,
        )
        assert probe == {"total": 1, "jobPostings": []}
        # Active failed Workday hosts dropped below 2 -> ciena.wd5 resumes
        res2 = client.post_json(
            "https://ciena.wd5.myworkdayjobs.com/wday/cxs/ciena/Careers/jobs",
            json_body={},
            retry_429=False,
        )
        assert res2 == {"total": 1, "jobPostings": []}

        # Advance past cooldown expiry -> bb.wd3 resumes too
        fail_hosts.remove("bb.wd3.myworkdayjobs.com")
        now += 901.0
        bb_ok = client.post_json(
            "https://bb.wd3.myworkdayjobs.com/wday/cxs/bb/BlackBerry/jobs",
            json_body={},
            retry_429=False,
        )
        assert bb_ok == {"total": 1, "jobPostings": []}
    finally:
        client.close()


def test_workday_connector_sends_standard_headers_and_fails_fast_on_list_and_detail() -> None:
    list_payload = _load_json("workday_list.json")
    detail_payload = _load_json("workday_detail.json")
    captured_headers: list[dict[str, str]] = []
    list_calls = 0
    detail_calls = 0
    fail_mode = "none"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal list_calls, detail_calls
        captured_headers.append(dict(request.headers))
        if request.url.path.endswith("/jobs"):
            list_calls += 1
            if fail_mode == "list_429":
                return httpx.Response(429, text="Too Many Requests")
            return httpx.Response(200, json=list_payload)
        detail_calls += 1
        if fail_mode == "detail_429":
            return httpx.Response(429, text="Too Many Requests")
        return httpx.Response(200, json=detail_payload)

    client = _make_mock_client(handler, max_retries=3)
    try:
        assert WorkdayConnector.detail_fetch_max_workers == 1
        connector = get_connector(
            "workday",
            "nvidia",
            {
                "tenant": "nvidia",
                "wd_instance": "wd5",
                "site": "NVIDIAExternalCareerSite",
                "limit": 20,
                "max_pages": 1,
            },
            client,
        )
        assert connector.check().ok is True
        jobs = connector.list_jobs()
        assert len(jobs) == 3
        connector.fetch_detail(jobs[0])

        assert len(captured_headers) == 3
        for hdrs in captured_headers:
            assert hdrs.get("origin") == "https://nvidia.wd5.myworkdayjobs.com"
            assert (
                hdrs.get("referer")
                == "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite"
            )
            assert hdrs.get("accept-language") == "en-US,en;q=0.9"

        # Fail fast on detail 429 (1 attempt, zero retries)
        fail_mode = "detail_429"
        detail_calls = 0
        with pytest.raises(RateLimitError, match="HTTP 429"):
            connector.fetch_detail(jobs[1])
        assert detail_calls == 1

        # Fail fast on list_jobs 429 (1 attempt, zero retries) after fresh client
    finally:
        client.close()

    client_list = _make_mock_client(handler, max_retries=3)
    try:
        fail_mode = "list_429"
        list_calls = 0
        connector_list = get_connector(
            "workday",
            "ciena",
            {"tenant": "ciena", "wd_instance": "wd5", "site": "Careers"},
            client_list,
        )
        with pytest.raises(RateLimitError, match="HTTP 429"):
            connector_list.list_jobs()
        assert list_calls == 1
    finally:
        client_list.close()


# ---------------------------------------------------------------------------
# Slice 10: structured workplace_type normalization
# ---------------------------------------------------------------------------


def test_normalize_workplace_type_canonical_values() -> None:
    from outwall.connectors import normalize_workplace_type

    assert normalize_workplace_type("Remote") == "remote"
    assert normalize_workplace_type("Fully Remote") == "remote"
    assert normalize_workplace_type("Hybrid") == "hybrid"
    assert normalize_workplace_type("On-site") == "onsite"
    assert normalize_workplace_type("OnSite") == "onsite"
    assert normalize_workplace_type("unspecified") is None
    assert normalize_workplace_type(None) is None
    assert normalize_workplace_type(True) is None


def test_ashby_connector_normalizes_workplace_type_and_is_remote() -> None:
    payload = {
        "jobs": [
            {"id": "a1", "title": "Kernel Engineer", "location": "Canada", "isRemote": True},
            {
                "id": "a2",
                "title": "Network Engineer",
                "location": "Toronto, ON",
                "workplaceType": "Hybrid",
                "isRemote": True,
            },
            {"id": "a3", "title": "SRE", "location": "Toronto, ON", "workplaceType": "OnSite"},
            {"id": "a4", "title": "Systems Engineer", "location": "Toronto, ON"},
        ]
    }
    client = _make_mock_client(lambda req: httpx.Response(200, json=payload))
    try:
        connector = get_connector("ashby", "acme", {"job_board_name": "acme"}, client)
        by_id = {j.external_id: j.workplace_type for j in connector.list_jobs()}
        assert by_id == {"a1": "remote", "a2": "hybrid", "a3": "onsite", "a4": None}
    finally:
        client.close()


def test_lever_connector_normalizes_workplace_type() -> None:
    payload = [
        {"id": "l1", "text": "Kernel Engineer", "workplaceType": "remote"},
        {"id": "l2", "text": "SRE", "workplaceType": "unspecified"},
        {"id": "l3", "text": "Network Engineer", "workplaceType": "hybrid"},
    ]
    client = _make_mock_client(lambda req: httpx.Response(200, json=payload))
    try:
        connector = get_connector("lever", "acme", {"site": "acme"}, client)
        by_id = {j.external_id: j.workplace_type for j in connector.list_jobs()}
        assert by_id == {"l1": "remote", "l2": None, "l3": "hybrid"}
    finally:
        client.close()


def test_smartrecruiters_connector_normalizes_remote_and_hybrid() -> None:
    list_payload = {
        "content": [
            {
                "id": "s1",
                "name": "Kernel Engineer",
                "location": {"fullLocation": "Canada", "remote": True, "hybrid": False},
            },
            {
                "id": "s2",
                "name": "Network Engineer",
                "location": {"fullLocation": "Toronto, ON, Canada", "remote": False},
            },
        ]
    }
    detail_payload = {
        "location": {"fullLocation": "Toronto, ON, Canada", "remote": False, "hybrid": True},
        "jobAd": {"sections": {}},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/companies/Acme/postings":
            return httpx.Response(200, json=list_payload)
        if request.url.path.endswith("/postings/s2"):
            return httpx.Response(200, json=detail_payload)
        if request.url.path.endswith("/postings/s1"):
            return httpx.Response(200, json={"location": {}, "jobAd": {}})
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "smartrecruiters", "acme", {"company_identifier": "Acme", "max_pages": 1}, client
        )
        jobs = {j.external_id: j for j in connector.list_jobs()}
        assert jobs["s1"].workplace_type == "remote"
        assert jobs["s2"].workplace_type is None

        assert connector.fetch_detail(jobs["s2"]).workplace_type == "hybrid"
        # Detail without structured flags must not wipe the list-derived value.
        assert connector.fetch_detail(jobs["s1"]).workplace_type == "remote"
    finally:
        client.close()


def test_workday_connector_normalizes_remote_type_list_and_detail() -> None:
    list_payload = {
        "total": 2,
        "jobPostings": [
            {
                "title": "Kernel Engineer",
                "externalPath": "/job/Canada/Kernel_JR1",
                "locationsText": "Canada",
                "remoteType": "Remote",
                "bulletFields": ["JR1"],
            },
            {
                "title": "Network Engineer",
                "externalPath": "/job/Toronto/Network_JR2",
                "locationsText": "2 Locations",
                "bulletFields": ["JR2"],
            },
        ],
    }
    detail_jr2 = {
        "jobPostingInfo": {
            "location": "Toronto, ON, Canada",
            "remoteType": "On-site",
            "jobDescription": "<p>C++</p>",
        }
    }
    detail_jr1 = {"jobPostingInfo": {"location": "Canada", "jobDescription": "<p>C++</p>"}}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json=list_payload)
        if "JR2" in request.url.path:
            return httpx.Response(200, json=detail_jr2)
        if "JR1" in request.url.path:
            return httpx.Response(200, json=detail_jr1)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "workday",
            "acme",
            {"tenant": "acme", "wd_instance": "wd5", "site": "Careers", "max_pages": 1},
            client,
        )
        jobs = {j.external_id: j for j in connector.list_jobs()}
        assert jobs["JR1"].workplace_type == "remote"
        assert jobs["JR2"].workplace_type is None
        assert connector.fetch_detail(jobs["JR2"]).workplace_type == "onsite"
        assert connector.fetch_detail(jobs["JR1"]).workplace_type == "remote"
    finally:
        client.close()


def test_apple_connector_maps_home_office_to_remote() -> None:
    search_payload = {
        "res": {
            "searchResults": [
                {
                    "positionId": "p1",
                    "postingTitle": "Kernel Engineer",
                    "homeOffice": True,
                    "locations": [{"name": "Canada", "countryName": "Canada"}],
                },
                {
                    "positionId": "p2",
                    "postingTitle": "Network Engineer",
                    "homeOffice": False,
                    "locations": [{"name": "Cupertino", "countryName": "United States"}],
                },
            ]
        }
    }
    detail_payload = {"res": {"homeOffice": True, "description": "Remote role"}}
    pages: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/search":
            body = json.loads(request.content.decode("utf-8"))
            pages.append(body["page"])
            if body["page"] == 1:
                return httpx.Response(200, json=search_payload)
            return httpx.Response(200, json={"res": {"searchResults": []}})
        if request.url.path == "/api/v1/jobDetails/p2":
            return httpx.Response(200, json=detail_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector("apple", "apple", {"queries": ["systems"]}, client)
        jobs = {j.external_id: j for j in connector.list_jobs()}
        assert jobs["p1"].workplace_type == "remote"
        assert jobs["p2"].workplace_type is None
        assert connector.fetch_detail(jobs["p2"]).workplace_type == "remote"
    finally:
        client.close()


def test_amazon_connector_marks_virtual_only_remote_but_not_mixed() -> None:
    search_payload = {
        "hits": 3,
        "jobs": [
            {
                "id_icims": "z1",
                "title": "Kernel Engineer",
                "locations": ["Virtual Location - Canada"],
                "description": "C++",
            },
            {
                "id_icims": "z2",
                "title": "Network Engineer",
                "locations": ["Toronto, ON, CAN", "Virtual Location - Canada"],
                "description": "C++",
            },
            {
                "id_icims": "z3",
                "title": "SRE",
                "location_type": "Virtual",
                "locations": ["Canada"],
                "description": "C++",
            },
        ],
    }
    client = _make_mock_client(lambda req: httpx.Response(200, json=search_payload))
    try:
        connector = get_connector("amazon", "amazon", {"max_pages": 1}, client)
        by_id = {j.external_id: j.workplace_type for j in connector.list_jobs()}
        assert by_id == {"z1": "remote", "z2": None, "z3": "remote"}
    finally:
        client.close()


def test_greenhouse_connector_leaves_workplace_type_unset() -> None:
    list_payload = _load_json("greenhouse_list.json")
    client = _make_mock_client(lambda req: httpx.Response(200, json=list_payload))
    try:
        connector = get_connector(
            "greenhouse", "cloudflare", {"board_token": "cloudflare"}, client
        )
        assert all(j.workplace_type is None for j in connector.list_jobs())
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Slice 13: normalized posted_at across connectors
# ---------------------------------------------------------------------------


class _FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):  # type: ignore[override]
        return datetime(2026, 12, 21, 15, 0, tzinfo=tz)


def test_connectors_populate_posted_at_from_fixtures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(workday_module, "datetime", _FixedDateTime)

    apple_search = _load_json("apple_search.json")

    def apple_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/search":
            return httpx.Response(200, json=apple_search)
        return httpx.Response(404, json={})

    client = _make_mock_client(apple_handler)
    try:
        connector = get_connector(
            "apple", "apple", {"queries": ["systems"], "max_pages": 1}, client
        )
        apple_jobs = {j.external_id: j for j in connector.list_jobs()}
    finally:
        client.close()
    assert apple_jobs["200581001"].posted_date == "2026-12-10"
    assert apple_jobs["200581001"].posted_at == datetime(2026, 12, 10, tzinfo=UTC)
    assert apple_jobs["200581002"].posted_date == "2026-12-11"
    assert apple_jobs["200581002"].posted_at == datetime(2026, 12, 11, tzinfo=UTC)
    assert apple_jobs["200581003"].posted_date == "2026-12-12"
    assert apple_jobs["200581003"].posted_at == datetime(2026, 12, 12, tzinfo=UTC)

    amazon_search = _load_json("amazon_search.json")

    def amazon_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/en/search.json":
            return httpx.Response(200, json=amazon_search)
        return httpx.Response(404, json={})

    client = _make_mock_client(amazon_handler)
    try:
        connector = get_connector("amazon", "amazon", {"max_pages": 1}, client)
        amazon_jobs = connector.list_jobs()
    finally:
        client.close()
    assert amazon_jobs[0].posted_date == "December 11, 2026"
    assert amazon_jobs[0].posted_at == datetime(2026, 12, 11, tzinfo=UTC)
    assert amazon_jobs[1].posted_date == "December 10, 2026"
    assert amazon_jobs[1].posted_at == datetime(2026, 12, 10, tzinfo=UTC)

    workday_list = _load_json("workday_list.json")
    workday_detail = _load_json("workday_detail.json")

    def workday_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json=workday_list)
        if "JR1988101" in request.url.path:
            return httpx.Response(200, json=workday_detail)
        return httpx.Response(404, json={})

    client = _make_mock_client(workday_handler)
    try:
        connector = get_connector(
            "workday",
            "nvidia",
            {
                "tenant": "nvidia",
                "wd_instance": "wd5",
                "site": "NVIDIAExternalCareerSite",
                "max_pages": 1,
            },
            client,
        )
        workday_jobs = {j.external_id: j for j in connector.list_jobs()}
        detailed = connector.fetch_detail(workday_jobs["JR1988101"])
    finally:
        client.close()
    assert workday_jobs["JR1988101"].posted_date == "Posted Today"
    assert workday_jobs["JR1988101"].posted_at == datetime(2026, 12, 21, tzinfo=UTC)
    assert workday_jobs["JR1988102"].posted_date == "Posted 2 Days Ago"
    assert workday_jobs["JR1988102"].posted_at == datetime(2026, 12, 19, tzinfo=UTC)
    assert workday_jobs["JR1988103"].posted_date == "Posted 3 Days Ago"
    assert workday_jobs["JR1988103"].posted_at == datetime(2026, 12, 18, tzinfo=UTC)
    assert detailed.posted_date == "Posted Today"
    assert detailed.posted_at == datetime(2026, 12, 21, tzinfo=UTC)

    greenhouse_list = _load_json("greenhouse_list.json")

    def greenhouse_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/boards/cloudflare/jobs":
            return httpx.Response(200, json=greenhouse_list)
        return httpx.Response(404, json={})

    client = _make_mock_client(greenhouse_handler)
    try:
        connector = get_connector(
            "greenhouse", "cloudflare", {"board_token": "cloudflare"}, client
        )
        greenhouse_jobs = {j.external_id: j for j in connector.list_jobs()}
    finally:
        client.close()
    assert greenhouse_jobs["6012345"].posted_date == "2026-12-10T18:00:00Z"
    assert greenhouse_jobs["6012345"].posted_at == datetime(
        2026, 12, 10, 18, tzinfo=UTC
    )
    assert greenhouse_jobs["6012346"].posted_date == "2026-12-11T12:00:00Z"
    assert greenhouse_jobs["6012346"].posted_at == datetime(
        2026, 12, 11, 12, tzinfo=UTC
    )

    lever_list = _load_json("lever_list.json")

    def lever_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v0/postings/palantir":
            return httpx.Response(200, json=lever_list)
        return httpx.Response(404, json={})

    client = _make_mock_client(lever_handler)
    try:
        connector = get_connector("lever", "palantir", {"site": "palantir"}, client)
        lever_jobs = connector.list_jobs()
    finally:
        client.close()
    assert lever_jobs[0].posted_date == "1796900000000"
    assert lever_jobs[0].posted_at == datetime.fromtimestamp(1796900000, tz=UTC)

    ashby_list = _load_json("ashby_list.json")

    def ashby_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/posting-api/job-board/anthropic":
            return httpx.Response(200, json=ashby_list)
        return httpx.Response(404, json={})

    client = _make_mock_client(ashby_handler)
    try:
        connector = get_connector(
            "ashby", "anthropic", {"job_board_name": "anthropic"}, client
        )
        ashby_jobs = connector.list_jobs()
    finally:
        client.close()
    assert ashby_jobs[0].posted_date == "2026-12-09T10:00:00Z"
    assert ashby_jobs[0].posted_at == datetime(2026, 12, 9, 10, tzinfo=UTC)

    sr_list = _load_json("smartrecruiters_list.json")

    def sr_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/companies/AristaNetworks/postings":
            return httpx.Response(200, json=sr_list)
        return httpx.Response(404, json={})

    client = _make_mock_client(sr_handler)
    try:
        connector = get_connector(
            "smartrecruiters",
            "arista",
            {"company_identifier": "AristaNetworks", "max_pages": 1},
            client,
        )
        sr_jobs = connector.list_jobs()
    finally:
        client.close()
    assert sr_jobs[0].posted_date == "2026-12-08T15:30:00.000Z"
    assert sr_jobs[0].posted_at == datetime(2026, 12, 8, 15, 30, tzinfo=UTC)


def test_workday_connector_uses_detail_only_posted_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(workday_module, "datetime", _FixedDateTime)
    list_payload = {
        "total": 1,
        "jobPostings": [
            {
                "title": "Detail Dated Role",
                "externalPath": "/job/CA/Detail_Role_JR9",
                "locationsText": "Canada",
                "bulletFields": ["JR9"],
            }
        ],
    }
    detail_payload = {
        "jobPostingInfo": {
            "id": "JR9",
            "location": "Canada",
            "postedOn": "Posted 2 Days Ago",
            "jobDescription": "<p>C++</p>",
        }
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json=list_payload)
        if "JR9" in request.url.path:
            return httpx.Response(200, json=detail_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "workday",
            "acme",
            {"tenant": "acme", "wd_instance": "wd5", "site": "Careers", "max_pages": 1},
            client,
        )
        listed = connector.list_jobs()
        assert len(listed) == 1
        assert listed[0].posted_date is None
        assert listed[0].posted_at is None
        detailed = connector.fetch_detail(listed[0])
    finally:
        client.close()
    assert detailed.posted_date == "Posted 2 Days Ago"
    assert detailed.posted_at == datetime(2026, 12, 19, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Slice 14: Workday tenant/host compatibility and config diagnostics
# ---------------------------------------------------------------------------


def test_workday_underscore_tenant_derives_hyphenated_host() -> None:
    list_payload = _load_json("workday_list.json")
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.url.path))
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json=list_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "workday",
            "ribbon",
            {
                "tenant": "vhr_genband",
                "wd_instance": "wd1",
                "site": "ribboncareers",
                "limit": 20,
                "max_pages": 1,
            },
            client,
        )
        assert connector.check().ok is True
        assert seen[0] == (
            "vhr-genband.wd1.myworkdayjobs.com",
            "/wday/cxs/vhr_genband/ribboncareers/jobs",
        )
        jobs = connector.list_jobs()
        assert len(jobs) == 3
        assert jobs[0].url.startswith(
            "https://vhr-genband.wd1.myworkdayjobs.com/en-US/ribboncareers/"
        )
    finally:
        client.close()


def test_workday_myworkdaysite_host_override_and_public_urls() -> None:
    list_payload = _load_json("workday_list.json")
    seen: list[tuple[str, str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.url.path, dict(request.headers)))
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json=list_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "workday",
            "guidewire",
            {
                "tenant": "guidewire",
                "wd_instance": "wd5",
                "site": "external",
                "host": "wd5.myworkdaysite.com",
                "limit": 20,
                "max_pages": 1,
            },
            client,
        )
        jobs = connector.list_jobs()
        assert len(jobs) == 3
        assert jobs[0].url.startswith(
            "https://wd5.myworkdaysite.com/en-US/recruiting/guidewire/external/"
        )
        host, path, headers = seen[0]
        assert host == "wd5.myworkdaysite.com"
        assert path == "/wday/cxs/guidewire/external/jobs"
        assert headers.get("origin") == "https://wd5.myworkdaysite.com"
        assert (
            headers.get("referer")
            == "https://wd5.myworkdaysite.com/en-US/recruiting/guidewire/external"
        )
    finally:
        client.close()


def test_workday_422_returns_actionable_config_error() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(422, text="Unprocessable Entity")

    client = _make_mock_client(handler, max_retries=3)
    try:
        connector = get_connector(
            "workday",
            "acme",
            {"tenant": "acme", "wd_instance": "wd5", "site": "Careers"},
            client,
        )
        health = connector.check()
        assert health.ok is False
        error = health.error or ""
        assert "HTTP 422" in error
        assert "tenant 'acme'" in error
        assert "wd_instance 'wd5'" in error
        assert "site 'Careers'" in error

        calls = 0
        with pytest.raises(ConnectorError) as exc_info:
            connector.list_jobs()
        assert exc_info.value.status_code == 422
        assert "tenant 'acme'" in str(exc_info.value)
        assert calls == 1

        from outwall.connectors import NormalizedJob

        calls = 0
        job = NormalizedJob(
            external_id="JR1",
            title="Kernel Engineer",
            raw_metadata={"external_path": "/job/CA/Kernel_JR1"},
        )
        with pytest.raises(ConnectorError) as detail_exc:
            connector.fetch_detail(job)
        assert detail_exc.value.status_code == 422
        assert "tenant 'acme'" in str(detail_exc.value)
        assert calls == 1
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Slice 14: Oracle Recruiting Cloud connector
# ---------------------------------------------------------------------------


def _oracle_finder_offset(request: httpx.Request) -> int:
    finder = request.url.params.get("finder", "")
    match = re.search(r"offset=(\d+)", finder)
    return int(match.group(1)) if match else -1


def test_oracle_recruiting_connector_paginates_lists_and_fetches_detail() -> None:
    list_payload = _load_json("oracle_recruiting_list.json")
    detail_payload = _load_json("oracle_recruiting_detail.json")
    offsets: list[int] = []

    page_two = {
        "items": [
            {
                "SiteNumber": "CX_1",
                "TotalJobsCount": 3,
                "requisitionList": [
                    {
                        "Id": "753719",
                        "Title": "Firmware Engineer",
                        "PostedDate": "2026-12-12",
                        "PrimaryLocation": "Vancouver, BC, Canada",
                        "WorkplaceType": "On-site",
                    }
                ],
            }
        ],
        "count": 1,
        "hasMore": False,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/recruitingCEJobRequisitions"):
            offset = _oracle_finder_offset(request)
            offsets.append(offset)
            finder = request.url.params.get("finder", "")
            assert "siteNumber=CX_1" in finder
            assert request.url.params.get("onlyData") == "true"
            if offset == 0:
                return httpx.Response(200, json=list_payload)
            return httpx.Response(200, json=page_two)
        if request.url.path.endswith("/recruitingCEJobRequisitionDetails"):
            finder = request.url.params.get("finder", "")
            if 'ById;Id="753717"' in finder:
                return httpx.Response(200, json=detail_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "oracle_recruiting",
            "akamai",
            {
                "host": "fa-extu-saasfaprod1.fa.ocs.oraclecloud.com",
                "site_number": "CX_1",
                "limit": 100,
                "max_pages": 2,
            },
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 2
        assert "total 3" in health.note

        offsets.clear()
        jobs = connector.list_jobs()
        assert offsets == [0, 100]
        assert [j.external_id for j in jobs] == ["753717", "753718", "753719"]
        first = jobs[0]
        assert first.title == "Senior Systems Engineer"
        assert first.locations == ["Toronto, ON, Canada", "Vancouver, BC, Canada"]
        assert first.posted_date == "2026-12-18"
        assert first.posted_at == datetime(2026, 12, 18, tzinfo=UTC)
        assert first.workplace_type == "hybrid"
        assert first.url == (
            "https://fa-extu-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/"
            "CandidateExperience/en/sites/CX_1/job/753717"
        )
        assert jobs[2].workplace_type == "onsite"

        detailed = connector.fetch_detail(first)
        assert detailed.detail_fetched is True
        assert "<" not in (detailed.description_text or "")
        assert "DPDK" in (detailed.description_text or "")
        assert "C++17" in (detailed.description_text or "")
        assert "Own the networking data plane" in (detailed.description_text or "")
        assert detailed.locations == [
            "Toronto, ON, Canada",
            "Vancouver, BC, Canada",
            "Austin, TX, United States",
        ]
        assert detailed.url.endswith("/job/753717")
    finally:
        client.close()


@pytest.mark.parametrize("status_code", [400, 404, 422])
def test_oracle_recruiting_connector_errors_include_host_and_site(
    status_code: int,
) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status_code, json={"detail": "bad"})

    client = _make_mock_client(handler, max_retries=3)
    try:
        connector = get_connector(
            "oracle_recruiting",
            "akamai",
            {
                "host": "https://fa-extu-saasfaprod1.fa.ocs.oraclecloud.com/",
                "site_number": "CX_1",
            },
            client,
        )
        health = connector.check()
        assert health.ok is False
        error = health.error or ""
        assert "Oracle Recruiting Cloud" in error
        assert f"HTTP {status_code}" in error
        assert "fa-extu-saasfaprod1.fa.ocs.oraclecloud.com" in error
        assert "CX_1" in error
        assert calls == 1

        calls = 0
        with pytest.raises(ConnectorError) as exc_info:
            connector.list_jobs()
        assert exc_info.value.status_code == status_code
        assert "Oracle Recruiting Cloud" in str(exc_info.value)
        assert calls == 1
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Slice 14: Eightfold connector
# ---------------------------------------------------------------------------


def test_eightfold_connector_paginates_search_and_fetches_detail() -> None:
    search_payload = _load_json("eightfold_search.json")
    detail_payload = _load_json("eightfold_detail.json")
    starts: list[int] = []

    page_two = {
        "status": 200,
        "data": {
            "count": 12,
            "positions": [
                {
                    "id": 1970393557053853,
                    "name": "Compiler Engineer",
                    "locations": ["Toronto, ON, Canada"],
                    "postedTs": 1796800000,
                    "department": "Core OS",
                    "workLocationOption": "hybrid",
                    "positionUrl": "/careers/job/1970393557053853",
                },
                {
                    "id": 1970393557053854,
                    "name": "Wireless Systems Engineer",
                    "locations": ["Vancouver, BC, Canada"],
                    "postedTs": 1796790000,
                    "department": "Devices",
                    "workLocationOption": "onsite",
                },
            ],
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/pcsx/search":
            assert request.url.params.get("domain") == "microsoft.com"
            assert request.url.params.get("query") == "network"
            assert request.url.params.get("location") == "Canada"
            assert request.url.params.get("sort_by") == "timestamp"
            start = int(request.url.params.get("start", "-1"))
            starts.append(start)
            if start == 0:
                return httpx.Response(200, json=search_payload)
            return httpx.Response(200, json=page_two)
        if request.url.path == "/api/pcsx/position_details":
            position_id = request.url.params.get("position_id", "")
            assert request.url.params.get("domain") == "microsoft.com"
            if position_id == "1970393557053843":
                return httpx.Response(200, json=detail_payload)
            if position_id == "1970393557053845":
                return httpx.Response(
                    200,
                    json={
                        "status": 200,
                        "data": {
                            "position": {
                                "id": 1970393557053845,
                                "jobDescription": "<p>Description only role.</p>",
                            }
                        },
                    },
                )
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "eightfold",
            "microsoft",
            {
                "host": "apply.careers.microsoft.com",
                "domain": "microsoft.com",
                "search_text": "network",
                "location": "Canada",
                "max_pages": 2,
            },
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 10
        assert "total 12" in health.note

        starts.clear()
        jobs = connector.list_jobs()
        assert starts == [0, 10]
        assert len(jobs) == 12
        first = jobs[0]
        assert first.external_id == "1970393557053843"
        assert first.title == "Senior Network Software Engineer"
        assert first.locations == ["Toronto, ON, Canada", "Vancouver, BC, Canada"]
        assert first.team == "Cloud + AI"
        assert first.posted_date == "1796900000"
        assert first.posted_at == datetime.fromtimestamp(1796900000, tz=UTC)
        assert first.workplace_type == "hybrid"
        assert first.url == (
            "https://apply.careers.microsoft.com/careers/job/1970393557053843"
        )
        assert jobs[2].workplace_type == "remote"
        assert jobs[11].url == (
            "https://apply.careers.microsoft.com/careers/job/1970393557053854"
        )

        detailed = connector.fetch_detail(first)
        assert detailed.detail_fetched is True
        assert "<" not in (detailed.description_text or "")
        assert "DPDK" in (detailed.description_text or "")
        assert "C++17" in (detailed.description_text or "")
        assert "Own the data plane performance" in (detailed.description_text or "")
        assert detailed.locations == ["Toronto, ON, Canada", "Vancouver, BC, Canada"]
        assert detailed.workplace_type == "hybrid"
        assert detailed.url == (
            "https://apply.careers.microsoft.com/careers/job/1970393557053843"
        )

        sparse_job = jobs[2]
        assert sparse_job.workplace_type == "remote"
        enriched = connector.fetch_detail(sparse_job)
        assert enriched.detail_fetched is True
        assert enriched.description_text == "Description only role."
        assert enriched.workplace_type == "remote"
        assert enriched.locations == ["United States"]
    finally:
        client.close()


def test_eightfold_connector_403_reports_pcsx_disabled() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(403, json={"message": "PCSX is not enabled for this user."})

    client = _make_mock_client(handler, max_retries=3)
    try:
        connector = get_connector(
            "eightfold",
            "valley",
            {"host": "valley.eightfold.ai", "domain": "valley.example"},
            client,
        )
        health = connector.check()
        assert health.ok is False
        error = health.error or ""
        assert "HTTP 403" in error
        assert "valley.eightfold.ai" in error
        assert "valley.example" in error
        assert "PCSX" in error
        assert calls == 1

        calls = 0
        with pytest.raises(ConnectorError) as exc_info:
            connector.list_jobs()
        assert exc_info.value.status_code == 403
        assert "PCSX" in str(exc_info.value)
        assert calls == 1
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Slice 15: Seed catalog config compatibility
# ---------------------------------------------------------------------------


def test_seed_company_configs_ericsson_eightfold() -> None:
    company = _load_default_company("ericsson")
    search_payload = _load_json("eightfold_search.json")
    seen: list[tuple[str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/pcsx/search":
            seen.append((request.url.host, dict(request.url.params)))
            if request.url.params.get("start") == "0":
                return httpx.Response(200, json=search_payload)
            return httpx.Response(
                200,
                json={"data": {"count": 12, "positions": []}},
            )
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            company["connector_type"],
            company["id"],
            company["connector_config_json"],
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert seen[0][0] == "jobs.ericsson.com"
        params = seen[0][1]
        assert params.get("domain") == "ericsson.com"
        assert params.get("query") == ""
        assert params.get("location") == ""

        jobs = connector.list_jobs()
        assert len(jobs) == 10
        assert all(
            job.url.startswith("https://jobs.ericsson.com/careers/job/")
            for job in jobs
        )
    finally:
        client.close()


@pytest.mark.parametrize(
    ("company_id", "expected_host", "expected_site"),
    [
        ("oracle", "eeho.fa.us2.oraclecloud.com", "CX_45001"),
        ("ford", "efds.fa.em5.oraclecloud.com", "CX_1"),
    ],
)
def test_seed_company_configs_oracle_recruiting_connectors(
    company_id: str, expected_host: str, expected_site: str
) -> None:
    company = _load_default_company(company_id)
    list_payload = _load_json("oracle_recruiting_list.json")
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/recruitingCEJobRequisitions"):
            finder = request.url.params.get("finder", "")
            seen.append((request.url.host, finder))
            assert request.url.host == expected_host
            assert f"siteNumber={expected_site}," in finder
            if "offset=0" in finder:
                return httpx.Response(200, json=list_payload)
            return httpx.Response(
                200,
                json={"items": [{"TotalJobsCount": 3, "requisitionList": []}]},
            )
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            company["connector_type"],
            company["id"],
            company["connector_config_json"],
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 2
        assert seen[0][0] == expected_host
        assert f"siteNumber={expected_site}," in seen[0][1]

        jobs = connector.list_jobs()
        assert len(jobs) == 2
        assert all(
            job.url.startswith(
                f"https://{expected_host}/hcmUI/CandidateExperience/en/sites/"
                f"{expected_site}/job/"
            )
            for job in jobs
        )
    finally:
        client.close()


@pytest.mark.parametrize(
    ("company_id", "expected_host", "expected_path", "expected_site_base"),
    [
        (
            "ribbon",
            "vhr-genband.wd1.myworkdayjobs.com",
            "/wday/cxs/vhr_genband/ribboncareers/jobs",
            "https://vhr-genband.wd1.myworkdayjobs.com/en-US/ribboncareers/",
        ),
        (
            "a10networks",
            "osv-a10networks.wd503.myworkdayjobs.com",
            "/wday/cxs/osv_a10networks/A10CareerSite/jobs",
            "https://osv-a10networks.wd503.myworkdayjobs.com/en-US/A10CareerSite/",
        ),
    ],
)
def test_seed_company_configs_workday_connectors(
    company_id: str,
    expected_host: str,
    expected_path: str,
    expected_site_base: str,
) -> None:
    company = _load_default_company(company_id)
    list_payload = _load_json("workday_list.json")
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.url.path))
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json=list_payload)
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            company["connector_type"],
            company["id"],
            company["connector_config_json"],
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert seen[0] == (expected_host, expected_path)

        jobs = connector.list_jobs()
        assert len(jobs) == 3
        assert all(job.url.startswith(expected_site_base) for job in jobs)
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Slice 16: PoliteHttpClient non-JSON text and streaming support
# ---------------------------------------------------------------------------


def test_http_client_get_text_cookie_isolation_and_challenge_fail_fast() -> None:
    seen_cookies: list[str | None] = []
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        seen_cookies.append(request.headers.get("cookie"))
        if request.url.path == "/challenge":
            return httpx.Response(
                403,
                headers={"cf-mitigated": "challenge"},
                text="<html>challenge</html>",
            )
        return httpx.Response(
            200,
            headers={"Set-Cookie": "session=abc123; Path=/"},
            text="<html>ok</html>",
        )

    client = _make_mock_client(handler, max_retries=3)
    try:
        body1 = client.get_text("https://example.test/page")
        body2 = client.get_text("https://example.test/page")
        assert body1 == "<html>ok</html>"
        assert body2 == "<html>ok</html>"
        assert seen_cookies == [None, None]

        calls = 0
        with pytest.raises(PortalChallengeError) as exc_info:
            client.get_text("https://example.test/challenge")
        assert exc_info.value.status_code == 403
        assert calls == 1
    finally:
        client.close()


def test_http_client_stream_bytes_early_close_and_errors() -> None:
    closed = False

    class _TrackedStream(httpx.SyncByteStream):
        def __init__(self, chunks: list[bytes]) -> None:
            self._chunks = chunks

        def __iter__(self):
            yield from self._chunks

        def close(self) -> None:
            nonlocal closed
            closed = True

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/stream":
            return httpx.Response(
                200,
                stream=_TrackedStream([b"<jobs>", b"<job>1</job>", b"<job>2</job>"]),
            )
        if request.url.path == "/missing":
            return httpx.Response(404, text="not found")
        if request.url.path == "/challenge":
            return httpx.Response(429, headers={"cf-mitigated": "challenge"}, text="gate")
        return httpx.Response(429, text="slow down")

    client = _make_mock_client(handler, max_retries=2)
    try:
        with client.stream_bytes("https://stream.test/stream", chunk_size=16) as chunks:
            first = next(chunks)
            assert first == b"<jobs><job>1</jo"
        assert closed is True

        with pytest.raises(ConnectorError) as exc_info:
            with client.stream_bytes("https://stream-missing.test/missing"):
                pass
        assert exc_info.value.status_code == 404

        with pytest.raises(PortalChallengeError) as ch_info:
            with client.stream_bytes("https://stream-challenge.test/challenge"):
                pass
        assert ch_info.value.status_code == 429

        with pytest.raises(RateLimitError) as rl_info:
            with client.stream_bytes("https://stream-rate.test/ratelimit"):
                pass
        assert rl_info.value.status_code == 429
    finally:
        client.close()


def test_http_client_retries_transient_empty_and_caps_non_json_retries() -> None:
    attempts: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        attempts[path] = attempts.get(path, 0) + 1
        if path == "/transient-empty":
            if attempts[path] == 1:
                return httpx.Response(200, headers={"content-type": "application/json"}, text="")
            return httpx.Response(200, json={"ok": True})
        if path == "/always-empty":
            return httpx.Response(200, headers={"content-type": "application/json"}, text="")
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text="<html>edge hiccup</html>",
        )

    client = _make_mock_client(handler, max_retries=2)
    try:
        assert client.get_json("https://retry.test/transient-empty") == {"ok": True}
        assert attempts["/transient-empty"] == 2

        with pytest.raises(ConnectorError) as empty_exc:
            client.get_json("https://retry.test/always-empty")
        assert attempts["/always-empty"] == 3
        assert empty_exc.value.status_code == 200
        assert "0 bytes" in str(empty_exc.value)
        assert "application/json" in str(empty_exc.value)

        with pytest.raises(ConnectorError) as html_exc:
            client.get_json("https://retry.test/always-html")
        assert attempts["/always-html"] == 2
        assert html_exc.value.status_code == 200
        assert "text/html" in str(html_exc.value)
        assert f"{len(b'<html>edge hiccup</html>')} bytes" in str(html_exc.value)
    finally:
        client.close()


def test_http_client_429_without_retry_after_uses_polite_backoff() -> None:
    clock = [0.0]
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="rate limited")

    client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        max_retries=2,
        backoff_base_seconds=0.5,
        sleep_fn=fake_sleep,
        monotonic_fn=lambda: clock[0],
        transport=httpx.MockTransport(handler),
    )
    try:
        with pytest.raises(RateLimitError) as exc_info:
            client.get_json("https://backoff.test/api/pcsx/search")
        assert exc_info.value.status_code == 429
        assert sleeps == [2.0, 4.0]
    finally:
        client.close()


def test_eightfold_connector_paces_requests_serializes_details_and_stops_cleanly_on_later_429() -> (
    None
):
    clock = [0.0]
    sleeps: list[float] = []
    seen_headers: list[dict[str, str]] = []
    search_payload = _load_json("eightfold_search.json")
    page_mode = {"fail_page": 1}

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        start = int(request.url.params.get("start", "0"))
        if page_mode["fail_page"] == 0 or (page_mode["fail_page"] == 1 and start >= 10):
            return httpx.Response(429, text="rate limited")
        return httpx.Response(200, json=search_payload)

    client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.25,
        max_retries=0,
        backoff_base_seconds=0.0,
        sleep_fn=fake_sleep,
        monotonic_fn=lambda: clock[0],
        transport=httpx.MockTransport(handler),
    )
    try:
        connector = get_connector(
            "eightfold",
            "microsoft",
            {
                "host": "apply.careers.microsoft.com",
                "domain": "microsoft.com",
                "max_pages": 3,
            },
            client,
        )
        assert connector.detail_fetch_max_workers == 1

        jobs = connector.list_jobs()
        assert len(jobs) == 10
        assert sleeps == [1.0]
        assert seen_headers[0].get("referer") == "https://apply.careers.microsoft.com/careers"
        assert seen_headers[0].get("accept-language") == "en-US,en;q=0.9"

        page_mode["fail_page"] = 0
        with pytest.raises(RateLimitError):
            connector.list_jobs()
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Slice 16: Eightfold legacy apply_v2 mode
# ---------------------------------------------------------------------------


def test_eightfold_apply_v2_mode_pagination_detail_and_validation() -> None:
    list_page1 = _load_json("eightfold_apply_v2_list.json")
    detail_payload = _load_json("eightfold_apply_v2_detail.json")
    seen_starts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/apply/v2/jobs":
            start = request.url.params.get("start", "0")
            seen_starts.append(start)
            if start == "0":
                return httpx.Response(200, json=list_page1)
            return httpx.Response(
                200,
                json={
                    "count": 3,
                    "positions": [
                        {
                            "id": 45226399,
                            "name": "Staff Firmware Engineer",
                            "location": "Boulder, CO, USA",
                            "department": "Platforms",
                            "t_create": 1793210000,
                            "work_location_option": "onsite",
                        }
                    ],
                },
            )
        if request.url.path == "/api/apply/v2/jobs/45226397":
            return httpx.Response(200, json=detail_payload)
        if request.url.path == "/api/apply/v2/jobs/45226398":
            return httpx.Response(
                200,
                json={"id": 45226398, "job_description": "<p>Kernel networking only.</p>"},
            )
        return httpx.Response(404, json={})

    client = _make_mock_client(handler)
    try:
        connector = get_connector(
            "eightfold",
            "netapp",
            {
                "host": "netapp.eightfold.ai",
                "domain": "netapp.com",
                "api_mode": "apply_v2",
                "max_pages": 2,
            },
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 2
        assert "total 3" in health.note

        seen_starts.clear()
        jobs = connector.list_jobs()
        assert seen_starts == ["0", "2"]
        assert len(jobs) == 3

        first = jobs[0]
        assert first.external_id == "45226397"
        assert first.locations == ["San Jose, CA, USA", "Vancouver, BC, Canada"]
        assert first.workplace_type == "hybrid"
        assert first.posted_at == datetime.fromtimestamp(1793200180, tz=UTC)

        second = jobs[1]
        assert second.posted_at == datetime.fromtimestamp(1793209000, tz=UTC)
        assert second.workplace_type == "remote"

        detailed = connector.fetch_detail(first)
        assert detailed.detail_fetched is True
        assert "RDMA" in (detailed.description_text or "")
        assert "<" not in (detailed.description_text or "")
        assert "Toronto, ON, Canada" in detailed.locations
        assert detailed.workplace_type == "hybrid"

        preserved = connector.fetch_detail(second)
        assert preserved.detail_fetched is True
        assert preserved.workplace_type == "remote"
        assert preserved.locations == ["Sunnyvale, CA, USA"]

        bad = get_connector(
            "eightfold",
            "bad-ef",
            {"host": "bad.eightfold.ai", "domain": "bad.com", "api_mode": "bogus"},
            client,
        )
        with pytest.raises(ConnectorError) as exc_info:
            bad.list_jobs()
        assert "pcsx" in str(exc_info.value)
        assert "apply_v2" in str(exc_info.value)
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Slice 16: Rippling connector
# ---------------------------------------------------------------------------


def test_rippling_connector_pagination_dedupe_detail_and_errors() -> None:
    list_fixture = _load_json("rippling_list.json")
    detail_fixture = _load_json("rippling_detail.json")
    seen_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/platform/api/ats/v2/board/todyl-inc/jobs":
            page = int(request.url.params.get("page", "0"))
            seen_pages.append(str(page))
            return httpx.Response(200, json=list_fixture["pages"][page])
        if request.url.path == (
            "/platform/api/ats/v1/board/todyl-inc/jobs/"
            "8c9ac053-92b6-4dab-80b0-3363180f19c2"
        ):
            return httpx.Response(200, json=detail_fixture)
        return httpx.Response(404, json={"detail": "Not found"})

    client = _make_mock_client(handler, max_retries=2)
    try:
        connector = get_connector(
            "rippling",
            "todyl",
            {"slug": "todyl-inc", "page_size": 2, "max_pages": 5},
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 2
        assert "total 3" in health.note

        seen_pages.clear()
        jobs = connector.list_jobs()
        assert seen_pages == ["0", "1"]
        assert len(jobs) == 2

        mixed = jobs[0]
        assert mixed.external_id == "8c9ac053-92b6-4dab-80b0-3363180f19c2"
        assert mixed.locations == ["Denver, CO", "Atlanta, GA"]
        assert mixed.workplace_type is None
        assert mixed.team == "Product & Engineering"

        remote_job = jobs[1]
        assert remote_job.workplace_type == "remote"

        detailed = connector.fetch_detail(mixed)
        assert detailed.detail_fetched is True
        assert "Todyl builds unified security" in (detailed.description_text or "")
        assert "eBPF" in (detailed.description_text or "")
        assert "<" not in (detailed.description_text or "")
        assert "Toronto, ON" in detailed.locations
        assert detailed.posted_at == datetime(2026, 10, 22, 21, 1, 12, 353000, tzinfo=UTC)
        assert detailed.salary_raw == "185,000 - 225,000 USD (yearly)"

        bad = get_connector("rippling", "missing", {"slug": "no-such-board"}, client)
        bad_health = bad.check()
        assert bad_health.ok is False
        assert "no-such-board" in (bad_health.error or "")

        with pytest.raises(ConnectorError) as exc_info:
            bad.list_jobs()
        assert exc_info.value.status_code == 404
        assert "no-such-board" in str(exc_info.value)
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Slice 16: Comeet connector
# ---------------------------------------------------------------------------


def test_comeet_connector_single_request_and_token_redaction() -> None:
    positions = _load_json("comeet_positions.json")
    secret_token = "PUBLIC_TEST_TOKEN_ABCDEF123456"
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if request.url.path == "/careers-api/2.0/company/72.006/positions":
            assert request.url.params.get("token") == secret_token
            assert request.url.params.get("details") == "true"
            return httpx.Response(200, json=positions)
        return httpx.Response(401, json={"status": 401, "message": "Invalid token"})

    client = _make_mock_client(handler, max_retries=2)
    try:
        connector = get_connector(
            "comeet",
            "drivenets",
            {"company_uid": "72.006", "token": secret_token},
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 2

        calls = 0
        jobs = connector.list_jobs()
        assert calls == 1
        assert len(jobs) == 2

        first = jobs[0]
        assert first.external_id == "AA.B6C"
        assert first.detail_fetched is True
        assert first.team == "R&D"
        assert first.locations == ["Tel Aviv - Tozeret Haaretz"]
        assert first.workplace_type == "hybrid"
        assert first.url == "https://drivenets.com/job/?id=AA.B6C"
        assert first.posted_at == datetime(2026, 12, 21, 10, 8, 58, tzinfo=UTC)
        assert "DPDK" in (first.description_text or "")
        assert "Description" in (first.description_text or "")
        assert "Requirements" in (first.description_text or "")

        second = jobs[1]
        assert second.locations == ["Toronto, ON, Canada"]
        assert second.workplace_type == "remote"
        assert second.url == "https://www.comeet.com/jobs/drivenets/72.006/BB.9D1"

        same = connector.fetch_detail(first)
        assert same.detail_fetched is True
        assert calls == 1

        bad = get_connector(
            "comeet",
            "bad-comeet",
            {"company_uid": "99.999", "token": secret_token},
            client,
        )
        bad_health = bad.check()
        assert bad_health.ok is False
        assert "company_uid" in (bad_health.error or "")
        assert "token" in (bad_health.error or "")
        assert secret_token not in (bad_health.error or "")

        with pytest.raises(ConnectorError) as exc_info:
            bad.list_jobs()
        assert exc_info.value.status_code == 401
        assert "99.999" in str(exc_info.value)
        assert secret_token not in str(exc_info.value)
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Slice 16: UKG Pro Recruiting connector
# ---------------------------------------------------------------------------


def test_ukg_pro_connector_list_detail_fallback_and_errors() -> None:
    list_fixture = _load_json("ukg_pro_list.json")
    detail_html = (_FIXTURES / "ukg_pro_detail.html").read_text(encoding="utf-8")
    seen_skips: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/JobBoardView/LoadSearchResults"):
            if "BADTENANT" in request.url.path:
                return httpx.Response(404, text="Not found")
            body = json.loads(request.content.decode("utf-8"))
            skip = int(body["opportunitySearch"]["Skip"])
            seen_skips.append(skip)
            page_idx = skip // 2
            return httpx.Response(200, json=list_fixture["pages"][page_idx])
        if request.url.path.endswith("/OpportunityDetail"):
            opp_id = request.url.params.get("opportunityId")
            if opp_id == "opp-101":
                return httpx.Response(200, text=detail_html)
            return httpx.Response(200, text="<html><body>No detail marker</body></html>")
        return httpx.Response(404, text="Not found")

    client = _make_mock_client(handler, max_retries=2)
    try:
        connector = get_connector(
            "ukg_pro",
            "applogicnetworks",
            {
                "host": "recruiting2.ultipro.com",
                "tenant": "PRO1053PROC",
                "board_id": "d6eed263-4950-420d-b9f8-5b1a441c931e",
                "limit": 2,
                "max_pages": 5,
            },
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 2
        assert "total 3" in health.note

        seen_skips.clear()
        jobs = connector.list_jobs()
        assert seen_skips == [0, 2]
        assert len(jobs) == 3

        first = jobs[0]
        assert first.external_id == "opp-101"
        assert first.detail_fetched is False
        assert first.locations == ["Waterloo, ON, Canada (Remote)"]
        assert first.workplace_type == "remote"
        assert "DPDK" in (first.description_text or "")

        third = jobs[2]
        assert third.locations == ["Ottawa, ON, Canada"]
        assert third.workplace_type == "hybrid"

        detailed = connector.fetch_detail(first)
        assert detailed.detail_fetched is True
        assert "100G+ packet flows" in (detailed.description_text or "")
        assert "Toronto, ON, Canada" in detailed.locations
        assert detailed.salary_raw == "170,000 - 210,000 CAD"

        fallback = connector.fetch_detail(jobs[1])
        assert fallback.detail_fetched is True
        assert "fallback verification" in (fallback.description_text or "")

        with pytest.raises(ConnectorError) as missing_exc:
            connector.fetch_detail(third)
        assert "opp-103" in str(missing_exc.value)

        bad = get_connector(
            "ukg_pro",
            "bad-ukg",
            {
                "host": "recruiting2.ultipro.com",
                "tenant": "BADTENANT",
                "board_id": "0000",
            },
            client,
        )
        bad_health = bad.check()
        assert bad_health.ok is False
        assert "BADTENANT" in (bad_health.error or "")
        assert "0000" in (bad_health.error or "")
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Slice 16: Google Careers XML feed connector
# ---------------------------------------------------------------------------


def test_google_careers_connector_streaming_filters_early_close_and_errors() -> None:
    feed_bytes = (_FIXTURES / "google_careers_feed.xml").read_bytes()
    bytes_read = 0
    stream_closed = False

    class _TrackedXmlStream(httpx.SyncByteStream):
        def __init__(self, payload: bytes) -> None:
            self._payload = payload

        def __iter__(self):
            nonlocal bytes_read
            for idx in range(0, len(self._payload), 128):
                chunk = self._payload[idx : idx + 128]
                bytes_read += len(chunk)
                yield chunk

        def close(self) -> None:
            nonlocal stream_closed
            stream_closed = True

    huge_xml = (
        b"<jobs>"
        + (
            b"<job><jobid>%d</jobid><title>Eng %d</title><description>C++</description>"
            b"<url>https://careers.google.com/%d</url><published>2026-12-20T00:00:00Z</published>"
            b"<employer>Google</employer><locations><location><city>SF</city><state>CA</state>"
            b"<country>USA</country></location></locations></job>"
        )
        * 300
        % tuple(v for i in range(300) for v in (i, i, i))
        + b"</jobs>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/feed.xml":
            return httpx.Response(200, stream=_TrackedXmlStream(feed_bytes))
        if request.url.path == "/huge.xml":
            return httpx.Response(200, stream=_TrackedXmlStream(huge_xml))
        if request.url.path == "/bad.xml":
            return httpx.Response(200, text="<jobs><job><broken>")
        return httpx.Response(503, text="unavailable")

    client = _make_mock_client(handler, max_retries=1)
    try:
        connector = get_connector(
            "google_careers",
            "google",
            {"feed_url": "https://google.test/feed.xml", "max_jobs": 10},
            client,
        )
        health = connector.check()
        assert health.ok is True
        assert health.sample_count == 4

        jobs = connector.list_jobs()
        assert len(jobs) == 4
        first = jobs[0]
        assert first.external_id == "128799456354017990"
        assert first.detail_fetched is True
        assert first.locations == ["Sunnyvale, CA, USA", "Seattle, WA, USA"]
        assert first.workplace_type == "hybrid"
        assert first.team == "Google | SOFTWARE_ENGINEERING, NETWORKING"
        assert "$195000 - $275000" in (first.description_text or "")
        assert jobs[1].workplace_type == "remote"
        assert jobs[2].workplace_type == "onsite"
        assert jobs[3].workplace_type == "hybrid"

        filtered = get_connector(
            "google_careers",
            "google-filtered",
            {
                "feed_url": "https://google.test/feed.xml",
                "employer": "DeepMind",
                "query": "rdma",
                "max_jobs": 10,
            },
            client,
        )
        f_jobs = filtered.list_jobs()
        assert [j.external_id for j in f_jobs] == ["128799456354017991"]

        capped = get_connector(
            "google_careers",
            "google-capped",
            {"feed_url": "https://google.test/feed.xml", "max_jobs": 2},
            client,
        )
        assert len(capped.list_jobs()) == 2

        bytes_read = 0
        stream_closed = False
        huge = get_connector(
            "google_careers",
            "google-huge",
            {"feed_url": "https://google.test/huge.xml"},
            client,
        )
        huge_health = huge.check()
        assert huge_health.ok is True
        assert huge_health.sample_count == 5
        assert stream_closed is True
        assert bytes_read < len(huge_xml)

        bad_xml = get_connector(
            "google_careers",
            "google-bad",
            {"feed_url": "https://google.test/bad.xml"},
            client,
        )
        bad_health = bad_xml.check()
        assert bad_health.ok is False
        assert "Malformed XML" in (bad_health.error or "")

        down = get_connector(
            "google_careers",
            "google-down",
            {"feed_url": "https://google.test/down.xml"},
            client,
        )
        with pytest.raises(ConnectorError) as exc_info:
            down.list_jobs()
        assert exc_info.value.status_code == 503
    finally:
        client.close()


def test_serpapi_google_jobs_normalization_filtering_and_pagination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from outwall.config import get_settings
    from outwall.connectors.serpapi_google_jobs import SerpApiGoogleJobsConnector

    page1 = _load_json("serpapi_google_jobs_page1.json")
    page2 = _load_json("serpapi_google_jobs_page2.json")
    empty_payload = _load_json("serpapi_google_jobs_empty.json")
    seen_requests: list[httpx.Request] = []
    secret_key = "sk_test_serpapi_secret_12345"

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        q = request.url.params.get("q", "")
        token = request.url.params.get("next_page_token")
        if q == "empty query":
            return httpx.Response(200, json=empty_payload)
        if q == "loop query":
            return httpx.Response(
                200,
                json={
                    "jobs_results": page1["jobs_results"][:1],
                    "serpapi_pagination": {"next_page_token": "same_tok"},
                },
            )
        if token == "tok_page_2":
            return httpx.Response(200, json=page2)
        return httpx.Response(200, json=page1)

    monkeypatch.setenv("OUTWALL_SERPAPI_API_KEY", secret_key)
    get_settings.cache_clear()
    client = _make_mock_client(handler)
    try:
        connector = SerpApiGoogleJobsConnector(
            company_id="amd",
            config={
                "query": "AMD software engineer",
                "company_match": "AMD, Advanced Micro Devices",
                "location": "United States",
                "gl": "us",
                "hl": "en",
                "chips": "date_posted:week",
            },
            http_client=client,
        )
        # Default max_pages=1
        jobs = connector.list_jobs()
        assert len(seen_requests) == 1
        params = seen_requests[0].url.params
        assert params["engine"] == "google_jobs"
        assert params["q"] == "AMD software engineer"
        assert params["api_key"] == secret_key
        assert params["location"] == "United States"
        assert params["gl"] == "us"
        assert params["hl"] == "en"
        assert params["chips"] == "date_posted:week"

        assert [j.external_id for j in jobs] == ["serp-amd-1", "serp-amd-2"]
        first, second = jobs
        assert first.title == "Senior Linux Kernel Engineer"
        assert first.locations == ["Austin, TX"]
        assert first.location_raw == "Austin, TX"
        assert first.team is None
        assert first.salary_raw == "$180K-$230K a year"
        assert first.workplace_type == "remote"
        assert first.detail_fetched is True
        assert first.url == "https://careers.amd.com/jobs/amd-1"
        assert first.posted_date == "3 days ago"
        assert first.posted_at is not None
        assert first.description_text is not None
        assert "Linux networking drivers" in first.description_text
        assert first.raw_metadata["company_name"] == "AMD"

        # Unlisted salary preserved as None and share_link fallback used
        assert second.salary_raw is None
        assert second.workplace_type is None
        assert second.url == (
            "https://www.google.com/search?ibp=htl;jobs#fpstate=tldetail&htidocid=serp-amd-2"
        )
        assert second.posted_date == "12 hours ago"

        # fetch_detail is a no-op with 0 additional HTTP requests
        enriched = connector.fetch_detail(first)
        assert enriched.detail_fetched is True
        assert len(seen_requests) == 1

        # Meta word-boundary check rejects "Metal Works"
        seen_requests.clear()
        meta = SerpApiGoogleJobsConnector(
            company_id="meta",
            config={"query": "Meta software engineer", "company_match": "Meta"},
            http_client=client,
        )
        assert meta.list_jobs() == []

        # max_pages=2 paginates and deduplicates overlapping job_id
        seen_requests.clear()
        paged = SerpApiGoogleJobsConnector(
            company_id="amd",
            config={
                "query": "AMD software engineer",
                "company_match": "AMD, Advanced Micro Devices",
                "max_pages": 2,
            },
            http_client=client,
        )
        paged_jobs = paged.list_jobs()
        assert len(seen_requests) == 2
        assert seen_requests[1].url.params["next_page_token"] == "tok_page_2"
        assert [j.external_id for j in paged_jobs] == [
            "serp-amd-1",
            "serp-amd-2",
            "serp-amd-3",
        ]

        # Repeated next_page_token terminates cleanly without looping
        seen_requests.clear()
        looped = SerpApiGoogleJobsConnector(
            company_id="amd",
            config={"query": "loop query", "max_pages": 5},
            http_client=client,
        )
        loop_jobs = looped.list_jobs()
        assert len(loop_jobs) == 1
        assert len(seen_requests) == 2

        # Empty-result payload yields [] and healthy check with sample_count=0
        seen_requests.clear()
        empty = SerpApiGoogleJobsConnector(
            company_id="amd",
            config={"query": "empty query"},
            http_client=client,
        )
        assert empty.list_jobs() == []
        empty_health = empty.check()
        assert empty_health.ok is True
        assert empty_health.sample_count == 0
    finally:
        client.close()
        get_settings.cache_clear()


def test_serpapi_google_jobs_secret_hygiene_and_redaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from outwall.config import get_settings
    from outwall.connectors.serpapi_google_jobs import SerpApiGoogleJobsConnector

    requests_made: list[httpx.Request] = []
    secret_key = "super_secret_serpapi_value_999"

    def handler(request: httpx.Request) -> httpx.Response:
        requests_made.append(request)
        q = request.url.params.get("q", "")
        if q == "http-401":
            return httpx.Response(401, json={"error": f"bad key {secret_key}"})
        if q == "http-429":
            return httpx.Response(429, json={"error": "rate limited"})
        if q == "timeout":
            raise httpx.ReadTimeout(f"timeout fetching {request.url}")
        if q == "json-err":
            return httpx.Response(
                200,
                json={"error": f"Your account has run out of searches ({secret_key})"},
            )
        return httpx.Response(500, text=f"server error api_key={secret_key}")

    monkeypatch.delenv("OUTWALL_SERPAPI_API_KEY", raising=False)
    get_settings.cache_clear()
    client = _make_mock_client(handler, max_retries=2)
    try:
        # Missing API key fails fast with 0 outbound requests
        missing = get_connector(
            "serpapi_google_jobs",
            "amd",
            {"query": "AMD software engineer"},
            client,
        )
        with pytest.raises(ConnectorError, match="OUTWALL_SERPAPI_API_KEY"):
            missing.list_jobs()
        health = missing.check()
        assert health.ok is False
        assert "OUTWALL_SERPAPI_API_KEY" in (health.error or "")
        assert requests_made == []

        # api_key in connector_config_json is rejected even if env key is set
        bad_cfg = SerpApiGoogleJobsConnector(
            company_id="amd",
            config={"query": "AMD", "api_key": secret_key},
            http_client=client,
            api_key=secret_key,
        )
        with pytest.raises(ConnectorError, match="OUTWALL_SERPAPI_API_KEY"):
            bad_cfg.list_jobs()
        assert bad_cfg.check().ok is False
        assert requests_made == []

        # HTTP 401, 429 (retry_429=False -> 1 attempt), timeout, and JSON error redact secret
        for query_mode, expected_calls in (
            ("http-401", 1),
            ("http-429", 1),
            ("timeout", 3),
            ("json-err", 1),
        ):
            requests_made.clear()
            conn = SerpApiGoogleJobsConnector(
                company_id="amd",
                config={"query": query_mode},
                http_client=client,
                api_key=secret_key,
            )
            with pytest.raises(ConnectorError) as exc_info:
                conn.list_jobs()
            msg = str(exc_info.value)
            assert secret_key not in msg
            assert f"api_key={secret_key}" not in msg
            assert len(requests_made) == expected_calls

            requests_made.clear()
            check_res = conn.check()
            assert check_res.ok is False
            assert secret_key not in (check_res.error or "")
    finally:
        client.close()
        get_settings.cache_clear()




