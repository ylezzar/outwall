"""End-to-end FastAPI TestClient integration tests with mocked ATS transports."""

from __future__ import annotations

import json
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from outwall.connectors import PoliteHttpClient
from outwall.main import create_app
from outwall.models import Company, Job, User, UserJobState

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "connectors"


def _load_json(filename: str) -> Any:
    return json.loads((_FIXTURES / filename).read_text(encoding="utf-8"))


def _build_ats_mock_transport(*, apple_forbidden: bool = False) -> httpx.MockTransport:
    apple_search = _load_json("apple_search.json")
    apple_detail = _load_json("apple_detail.json")
    workday_list = _load_json("workday_list.json")
    workday_detail = _load_json("workday_detail.json")
    greenhouse_list = _load_json("greenhouse_list.json")
    greenhouse_detail = _load_json("greenhouse_detail.json")
    oracle_list = _load_json("oracle_recruiting_list.json")
    oracle_detail = _load_json("oracle_recruiting_detail.json")
    eightfold_search = _load_json("eightfold_search.json")
    eightfold_apply_v2_list = _load_json("eightfold_apply_v2_list.json")
    rippling_list = _load_json("rippling_list.json")
    comeet_positions = _load_json("comeet_positions.json")
    ukg_pro_list = _load_json("ukg_pro_list.json")
    google_feed_xml = (_FIXTURES / "google_careers_feed.xml").read_text(encoding="utf-8")
    serpapi_page1 = _load_json("serpapi_google_jobs_page1.json")
    serpapi_page2 = _load_json("serpapi_google_jobs_page2.json")

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        path = request.url.path

        if host == "jobs.apple.com":
            if apple_forbidden:
                return httpx.Response(403, text="Forbidden")
            if path == "/api/v1/search":
                body = json.loads(request.content.decode("utf-8"))
                if body.get("page") == 1 and body.get("query") == "systems":
                    return httpx.Response(200, json=apple_search)
                return httpx.Response(200, json={"res": {"searchResults": []}})
            if path == "/api/v1/jobDetails/200581001":
                return httpx.Response(200, json=apple_detail)
            if path == "/api/v1/jobDetails/200581002":
                return httpx.Response(
                    200,
                    json={
                        "res": {
                            "positionId": "200581002",
                            "postingTitle": "Senior Network Management Engineer",
                            "locations": [
                                {
                                    "name": "Seattle",
                                    "stateProvince": "WA",
                                    "countryName": "United States",
                                }
                            ],
                            "jobSummary": (
                                "<p>Build Linux kernel networking and eBPF telemetry.</p>"
                            ),
                            "keyQualifications": "<p>C++, DPDK, eBPF, RDMA, 5G, and BGP.</p>",
                            "payAndBenefits": "<p>Base pay is between $190,000 and $265,000.</p>",
                        }
                    },
                )

        if host.endswith("myworkdayjobs.com"):
            if path.endswith("/jobs"):
                return httpx.Response(200, json=workday_list)
            if "JR1988101" in path:
                return httpx.Response(200, json=workday_detail)
            if "JR1988102" in path:
                return httpx.Response(
                    200,
                    json={
                        "jobPostingInfo": {
                            "id": "JR1988102",
                            "title": "Principal DPDK Kernel Engineer",
                            "location": "US, TX, Austin",
                            "additionalLocations": ["US, NC, Durham"],
                            "jobDescription": "<p>DPDK kernel packet processing.</p>",
                        }
                    },
                )
            if "JR1988103" in path:
                return httpx.Response(
                    200,
                    json={
                        "jobPostingInfo": {
                            "id": "JR1988103",
                            "title": "Low-Salary Junior Systems Analyst",
                            "location": "Redmond, WA, USA",
                            "additionalLocations": [],
                            "jobDescription": (
                                "<p>Support C++ DPDK eBPF networking systems. "
                                "Base salary range: $110,000 - $130,000.</p>"
                            ),
                        }
                    },
                )

        if host == "boards-api.greenhouse.io":
            if path == "/v1/boards/cloudflare/jobs":
                return httpx.Response(200, json=greenhouse_list)
            if path == "/v1/boards/cloudflare/jobs/6012346":
                return httpx.Response(200, json=greenhouse_detail)

        if host.endswith(".oraclecloud.com"):
            if path.endswith("/recruitingCEJobRequisitions"):
                return httpx.Response(200, json=oracle_list)
            if path.endswith("/recruitingCEJobRequisitionDetails"):
                return httpx.Response(200, json=oracle_detail)

        if host == "apply.careers.microsoft.com":
            if path == "/api/pcsx/search":
                return httpx.Response(200, json=eightfold_search)

        if host == "netapp.eightfold.ai":
            if path == "/api/apply/v2/jobs":
                return httpx.Response(200, json=eightfold_apply_v2_list)

        if host == "api.rippling.com":
            if path == "/platform/api/ats/v2/board/todyl-inc/jobs":
                return httpx.Response(200, json=rippling_list["pages"][0])

        if host == "www.comeet.co":
            if path == "/careers-api/2.0/company/72.006/positions":
                return httpx.Response(200, json=comeet_positions)

        if host == "recruiting2.ultipro.com":
            if path.endswith("/JobBoardView/LoadSearchResults"):
                return httpx.Response(200, json=ukg_pro_list["pages"][0])

        if host == "www.google.com":
            if path == "/about/careers/applications/jobs/feed.xml":
                return httpx.Response(200, text=google_feed_xml)

        if host == "serpapi.com":
            if path == "/search.json":
                if request.url.params.get("next_page_token") == "tok_page_2":
                    return httpx.Response(200, json=serpapi_page2)
                return httpx.Response(200, json=serpapi_page1)

        return httpx.Response(404, json={"error": f"Unhandled mock route: {host}{path}"})

    return httpx.MockTransport(handler)


def _create_test_client(
    tmp_path: Path, *, apple_forbidden: bool = False
) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "integration.db"
    http_client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        max_retries=1,
        backoff_base_seconds=0.0,
        transport=_build_ats_mock_transport(apple_forbidden=apple_forbidden),
    )
    app = create_app(
        database_url=f"sqlite+pysqlite:///{db_path}",
        http_client=http_client,
    )
    with TestClient(app) as client:
        yield client
    http_client.close()


def test_health_and_seeded_defaults(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body == {
            "status": "ok",
            "database": "connected",
            "default_user_id": "local-default",
            "worker_status": "idle",
            "scheduler_status": "idle",
        }

        territories = client.get("/api/v1/territories").json()
        assert len(territories) == 8
        assert territories[0]["slug"] == "bay_area"
        remote = next(t for t in territories if t["slug"] == "remote_canada")
        assert remote["remote_only"] is True
        remote_us = next(t for t in territories if t["slug"] == "remote_us")
        assert remote_us["remote_only"] is True

        companies = client.get("/api/v1/companies").json()
        assert len(companies) == 62
        companies_by_id = {c["id"]: c for c in companies}
        assert "ciena" in companies_by_id
        assert "microsoft" in companies_by_id
        assert "palantir" not in companies_by_id
        expected_new_connectors = {
            "a10networks": "workday",
            "ericsson": "eightfold",
            "ford": "oracle_recruiting",
            "oracle": "oracle_recruiting",
            "ribbon": "workday",
            "applogicnetworks": "ukg_pro",
            "drivenets": "comeet",
            "google": "google_careers",
            "netapp": "eightfold",
            "todyl": "rippling",
            "uber": "oracle_recruiting",
        }
        for company_id, connector_type in expected_new_connectors.items():
            assert companies_by_id[company_id]["connector_type"] == connector_type
            assert companies_by_id[company_id]["enabled"] is True
        assert companies_by_id["netapp"]["connector_config_json"]["api_mode"] == "apply_v2"
        for serpapi_id in ("amd", "github", "keysight", "meta", "molex", "siemens"):
            entry = companies_by_id[serpapi_id]
            assert entry["connector_type"] == "serpapi_google_jobs"
            assert entry["enabled"] is True
            assert entry["broad_portal"] is True
            cfg = entry["connector_config_json"]
            assert cfg["max_pages"] == 1
            assert cfg["min_refresh_hours"] == 24
            assert all(str(k).strip().lower() != "api_key" for k in cfg)
        assert all(c["enabled"] for c in companies)


def test_company_crud_validation_and_live_check(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path, apple_forbidden=True):
        invalid = client.post(
            "/api/v1/companies",
            json={
                "id": "unknown_co",
                "name": "Unknown Co",
                "connector_type": "unknown_ats",
                "connector_config_json": {},
            },
        )
        assert invalid.status_code == 422

        created = client.post(
            "/api/v1/companies",
            json={
                "id": "custom_gh",
                "name": "Custom GH",
                "connector_type": "greenhouse",
                "connector_config_json": {"board_token": "cloudflare"},
                "broad_portal": False,
                "enabled": True,
            },
        )
        assert created.status_code == 201
        assert created.json()["id"] == "custom_gh"

        dup = client.post(
            "/api/v1/companies",
            json={
                "id": "custom_gh",
                "name": "Custom GH",
                "connector_type": "greenhouse",
            },
        )
        assert dup.status_code == 409

        patched = client.patch("/api/v1/companies/custom_gh", json={"enabled": False})
        assert patched.status_code == 200
        assert patched.json()["enabled"] is False

        check_resp = client.post(
            "/api/v1/companies/check",
            json={"company_ids": ["apple", "cloudflare"]},
        )
        assert check_resp.status_code == 200
        results = {item["company_id"]: item for item in check_resp.json()["results"]}
        assert results["apple"]["ok"] is False
        assert "403" in (results["apple"]["error"] or "")
        assert results["cloudflare"]["ok"] is True
        assert results["cloudflare"]["sample_count"] == 2


def test_territories_put_persists_changes(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        current = client.get("/api/v1/territories").json()
        updated_payload = [
            {
                "slug": item["slug"],
                "label": item["label"],
                "country": item["country"],
                "currency": item["currency"],
                "min_base_salary": (
                    195000 if item["slug"] == "bay_area" else item["min_base_salary"]
                ),
                "priority": item["priority"],
                "patterns_json": item["patterns_json"],
                "exclude_patterns_json": item["exclude_patterns_json"],
                "ambiguous_city_json": item["ambiguous_city_json"],
                "state_abbrev": item["state_abbrev"],
            }
            for item in current
        ]
        put_resp = client.put("/api/v1/territories", json={"territories": updated_payload})
        assert put_resp.status_code == 200
        bay = next(t for t in put_resp.json() if t["slug"] == "bay_area")
        assert bay["min_base_salary"] == 195000


def test_territories_put_persists_remote_only(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        current = client.get("/api/v1/territories").json()
        payload = []
        for item in current:
            entry = {
                "slug": item["slug"],
                "label": item["label"],
                "country": item["country"],
                "currency": item["currency"],
                "min_base_salary": item["min_base_salary"],
                "priority": item["priority"],
                "patterns_json": item["patterns_json"],
                "exclude_patterns_json": item["exclude_patterns_json"],
                "ambiguous_city_json": item["ambiguous_city_json"],
                "state_abbrev": item["state_abbrev"],
            }
            if item["slug"] == "bay_area":
                entry["remote_only"] = True
            # All other territories omit remote_only and must default to false.
            payload.append(entry)

        put_resp = client.put("/api/v1/territories", json={"territories": payload})
        assert put_resp.status_code == 200
        by_slug = {t["slug"]: t for t in put_resp.json()}
        assert by_slug["bay_area"]["remote_only"] is True
        assert by_slug["toronto_on"]["remote_only"] is False
        assert by_slug["remote_canada"]["remote_only"] is False
        assert by_slug["remote_us"]["remote_only"] is False

        fetched = {t["slug"]: t for t in client.get("/api/v1/territories").json()}
        assert fetched["bay_area"]["remote_only"] is True
        assert fetched["toronto_on"]["remote_only"] is False
        assert fetched["remote_canada"]["remote_only"] is False
        assert fetched["remote_us"]["remote_only"] is False


def test_expedition_apple_workday_and_pending_batch(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        # 1. Run Apple expedition
        apple_exp_resp = client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["apple"], "max_batch": 25},
        )
        assert apple_exp_resp.status_code == 201
        apple_exp = apple_exp_resp.json()
        assert apple_exp["status"] == "completed"
        assert apple_exp["raw_fetched"] == 3
        assert apple_exp["new_unseen"] == 3
        assert apple_exp["territory_matched"] == 2
        assert apple_exp["passed_pre_filter"] == 2
        assert apple_exp["salary_rejected"] == 0
        assert apple_exp["ready_for_flare"] == 2
        assert apple_exp["errors"] == {}

        # Verify GET /api/v1/expeditions/{id}
        fetched_exp = client.get(f"/api/v1/expeditions/{apple_exp['id']}")
        assert fetched_exp.status_code == 200
        assert fetched_exp.json()["id"] == apple_exp["id"]

        # 2. Run Workday (NVIDIA) expedition verifying placeholder resolution & salary reject
        nv_exp_resp = client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["nvidia"], "max_batch": 25},
        )
        assert nv_exp_resp.status_code == 201
        nv_exp = nv_exp_resp.json()
        assert nv_exp["raw_fetched"] == 3
        assert nv_exp["territory_matched"] == 2  # JR1988101 & JR1988103; JR1988102 resolved TX/NC
        assert nv_exp["salary_rejected"] == 1  # JR1988103 below $165k WA floor
        assert nv_exp["ready_for_flare"] == 1  # JR1988101 straddles $185k CA floor

        # 3. Pending batch ordered by pre_score desc with required context fields
        batch_resp = client.get("/api/v1/jobs/pending-batch?limit=25")
        assert batch_resp.status_code == 200
        batch = batch_resp.json()
        assert batch["count"] == 3
        scores = [item["pre_score"] for item in batch["items"]]
        assert scores == sorted(scores, reverse=True)
        for item in batch["items"]:
            assert item["description_text"]
            assert item["matched_territory"] in {"bay_area", "san_diego", "washington_us"}
            assert isinstance(item["min_base_floor"], int)
            assert item["salary_status"] in {"meets_floor", "straddles_floor", "unlisted"}

        # 4. Query /api/v1/jobs filters & single job detail
        filtered_jobs = client.get(
            "/api/v1/jobs",
            params={"company_id": "nvidia", "triage_status": "filtered_salary"},
        ).json()
        assert filtered_jobs["total"] == 1
        assert filtered_jobs["items"][0]["external_id"] == "JR1988103"

        loc_rejected = client.get(
            "/api/v1/jobs",
            params={"company_id": "nvidia", "triage_status": "filtered_location"},
        ).json()
        assert loc_rejected["total"] == 1
        assert loc_rejected["items"][0]["external_id"] == "JR1988102"

        search_res = client.get("/api/v1/jobs", params={"search": "Cellular"}).json()
        assert search_res["total"] == 1
        job_id = search_res["items"][0]["id"]

        detail = client.get(f"/api/v1/jobs/{job_id}")
        assert detail.status_code == 200
        detail_json = detail.json()
        assert detail_json["id"] == job_id
        assert "between $150,400 and $277,600" in detail_json["description_text"]


def test_fault_isolation_and_user_state_preservation(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path, apple_forbidden=True):
        # Insert an unsupported connector directly in DB to verify expedition fault isolation
        with client.app.state.session_factory() as session:
            session.add(
                Company(
                    id="broken_portal",
                    name="Broken Portal",
                    connector_type="unsupported_ats",
                    connector_config_json={},
                    enabled=True,
                )
            )
            session.commit()

        exp_resp = client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["apple", "broken_portal", "cloudflare"], "max_batch": 25},
        )
        assert exp_resp.status_code == 201
        exp = exp_resp.json()
        assert "apple" in exp["errors"]
        assert "403" in exp["errors"]["apple"]
        assert "broken_portal" in exp["errors"]
        assert exp["ready_for_flare"] == 2  # Cloudflare's 2 jobs succeeded despite failures

        with client.app.state.session_factory() as session:
            apple_row = session.get(Company, "apple")
            assert apple_row is not None and apple_row.last_error is not None

            cf_job = session.scalar(
                select(Job).where(Job.company_id == "cloudflare", Job.external_id == "6012345")
            )
            assert cf_job is not None
            first_seen_before = cf_job.first_seen_at
            last_seen_before = cf_job.last_seen_at

            state = session.scalar(
                select(UserJobState).where(UserJobState.job_id == cf_job.id)
            )
            assert state is not None
            state.triage_status = "saved"
            session.commit()

        # Re-run Cloudflare expedition: saved state MUST be preserved
        rerun = client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["cloudflare"], "max_batch": 25},
        )
        assert rerun.status_code == 201
        assert rerun.json()["new_unseen"] == 0

        with client.app.state.session_factory() as session:
            cf_job_after = session.scalar(
                select(Job).where(Job.company_id == "cloudflare", Job.external_id == "6012345")
            )
            assert cf_job_after is not None
            assert cf_job_after.first_seen_at == first_seen_before
            assert cf_job_after.last_seen_at >= last_seen_before
            state_after = session.scalar(
                select(UserJobState).where(UserJobState.job_id == cf_job_after.id)
            )
            assert state_after is not None
            assert state_after.triage_status == "saved"


def test_jobs_salary_status_filter_and_cors(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        exp_resp = client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["apple", "nvidia"], "max_batch": 25},
        )
        assert exp_resp.status_code == 201

        meets_resp = client.get("/api/v1/jobs", params={"salary_status": "meets_floor"})
        assert meets_resp.status_code == 200
        meets_data = meets_resp.json()
        assert meets_data["total"] >= 1
        assert all(item["salary_status"] == "meets_floor" for item in meets_data["items"])

        unlisted_resp = client.get("/api/v1/jobs", params={"salary_status": "unlisted"})
        assert unlisted_resp.status_code == 200
        unlisted_data = unlisted_resp.json()
        assert unlisted_data["total"] >= 1
        assert all(item["salary_status"] == "unlisted" for item in unlisted_data["items"])

        below_resp = client.get("/api/v1/jobs", params={"salary_status": "below_floor"})
        assert below_resp.status_code == 200
        below_data = below_resp.json()
        assert below_data["total"] == 1
        assert below_data["items"][0]["external_id"] == "JR1988103"

        invalid_resp = client.get("/api/v1/jobs", params={"salary_status": "invalid"})
        assert invalid_resp.status_code == 422

        preflight = client.options(
            "/api/v1/jobs",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "PATCH",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"
        allow_methods = preflight.headers.get("access-control-allow-methods", "")
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            assert method in allow_methods

        allowed_get = client.get(
            "/api/v1/jobs",
            headers={"Origin": "http://localhost:5173"},
        )
        assert allowed_get.status_code == 200
        assert allowed_get.headers.get("access-control-allow-origin") == "http://localhost:5173"

        blocked_get = client.get(
            "/api/v1/jobs",
            headers={"Origin": "https://evil.example"},
        )
        assert blocked_get.status_code == 200
        assert "access-control-allow-origin" not in blocked_get.headers


def test_jobs_workplace_type_filter_and_payload(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        with client.app.state.session_factory() as session:
            jobs = [
                ("job-remote-1", "remote"),
                ("job-hybrid-1", "hybrid"),
                ("job-onsite-1", "onsite"),
                ("job-unknown-1", None),
            ]
            for job_id, workplace_type in jobs:
                session.add(
                    Job(
                        id=job_id,
                        company_id="apple",
                        external_id=f"ext-{job_id}",
                        title=f"Role {job_id}",
                        location_raw="Canada",
                        locations_json=["Canada"],
                        url=f"https://example.test/{job_id}",
                        workplace_type=workplace_type,
                    )
                )
                session.add(
                    UserJobState(
                        id=f"state-{job_id}",
                        user_id="local-default",
                        job_id=job_id,
                        triage_status="pending_flare",
                        pre_score=50,
                        salary_status="unlisted",
                    )
                )
            session.commit()

        for value, expected_ids in (
            ("remote", ["job-remote-1"]),
            ("hybrid", ["job-hybrid-1"]),
            ("onsite", ["job-onsite-1"]),
        ):
            resp = client.get("/api/v1/jobs", params={"workplace_type": value})
            assert resp.status_code == 200
            data = resp.json()
            assert data["total"] == len(expected_ids)
            assert {item["id"] for item in data["items"]} == set(expected_ids)
            assert all(item["workplace_type"] == value for item in data["items"])

        invalid = client.get("/api/v1/jobs", params={"workplace_type": "invalid"})
        assert invalid.status_code == 422

        all_jobs = client.get("/api/v1/jobs").json()
        by_id = {item["id"]: item for item in all_jobs["items"]}
        assert by_id["job-remote-1"]["workplace_type"] == "remote"
        assert by_id["job-unknown-1"]["workplace_type"] is None

        detail = client.get("/api/v1/jobs/job-remote-1").json()
        assert detail["workplace_type"] == "remote"

        pending = client.get("/api/v1/jobs/pending-batch").json()
        pending_by_id = {item["id"]: item for item in pending["items"]}
        assert pending_by_id["job-hybrid-1"]["workplace_type"] == "hybrid"
        assert pending_by_id["job-unknown-1"]["workplace_type"] is None


def test_delete_company_cascades_jobs_and_handles_missing(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        exp_resp = client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["cloudflare"], "max_batch": 25},
        )
        assert exp_resp.status_code == 201
        jobs_before = client.get("/api/v1/jobs", params={"company_id": "cloudflare"}).json()
        assert jobs_before["total"] >= 1

        del_resp = client.delete("/api/v1/companies/cloudflare")
        assert del_resp.status_code == 204

        companies = client.get("/api/v1/companies").json()
        assert all(c["id"] != "cloudflare" for c in companies)

        jobs_after = client.get("/api/v1/jobs", params={"company_id": "cloudflare"}).json()
        assert jobs_after["total"] == 0

        missing_resp = client.delete("/api/v1/companies/does-not-exist")
        assert missing_resp.status_code == 404


def test_repeat_workday_expedition_preserves_locations_and_skips_cached_details(
    tmp_path: Path,
) -> None:
    workday_list = _load_json("workday_list.json")
    workday_detail = _load_json("workday_detail.json")
    detail_requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/jobs"):
            return httpx.Response(200, json=workday_list)
        detail_requests.append(path)
        if "JR1988101" in path:
            return httpx.Response(200, json=workday_detail)
        if "JR1988102" in path:
            return httpx.Response(
                200,
                json={
                    "jobPostingInfo": {
                        "id": "JR1988102",
                        "title": "Principal DPDK Kernel Engineer",
                        "location": "US, TX, Austin",
                        "additionalLocations": ["US, NC, Durham"],
                        "jobDescription": "<p>DPDK kernel packet processing.</p>",
                    }
                },
            )
        if "JR1988103" in path:
            return httpx.Response(
                200,
                json={
                    "jobPostingInfo": {
                        "id": "JR1988103",
                        "title": "Low-Salary Junior Systems Analyst",
                        "location": "Redmond, WA, USA",
                        "additionalLocations": [],
                        "jobDescription": (
                            "<p>Support C++ DPDK eBPF networking systems. "
                            "Base salary range: $110,000 - $130,000.</p>"
                        ),
                    }
                },
            )
        return httpx.Response(404, json={})

    http_client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        max_retries=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'reuse.db'}",
        http_client=http_client,
        enable_background_workers=False,
    )
    try:
        with TestClient(app) as client:
            first = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["nvidia"], "max_batch": 25},
            )
            assert first.status_code == 201
            assert len(detail_requests) == 3

            with client.app.state.session_factory() as session:
                job = session.scalar(
                    select(Job).where(Job.company_id == "nvidia", Job.external_id == "JR1988101")
                )
                assert job is not None
                assert job.locations_json == [
                    "US, CA, Santa Clara",
                    "US, WA, Redmond",
                    "US, TX, Austin",
                ]
                assert job.location_raw != "3 Locations"

            # Second run: list returns "3 Locations" placeholder again,
            # but resolved locations stay intact and zero detail GETs fire.
            detail_requests.clear()
            second = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["nvidia"], "max_batch": 25},
            )
            assert second.status_code == 201
            assert detail_requests == []

            with client.app.state.session_factory() as session:
                job_after = session.scalar(
                    select(Job).where(Job.company_id == "nvidia", Job.external_id == "JR1988101")
                )
                assert job_after is not None
                assert job_after.locations_json == [
                    "US, CA, Santa Clara",
                    "US, WA, Redmond",
                    "US, TX, Austin",
                ]
    finally:
        http_client.close()


def test_repeat_workday_expedition_preserves_cached_remote_workplace_type(
    tmp_path: Path,
) -> None:
    list_payload = {
        "total": 1,
        "jobPostings": [
            {
                "title": "Principal DPDK Kernel Engineer",
                "externalPath": "/job/Canada/Principal-DPDK-Kernel-Engineer_JR2000001",
                "locationsText": "2 Locations",
                "bulletFields": ["JR2000001"],
            }
        ],
    }
    detail_payload = {
        "jobPostingInfo": {
            "id": "JR2000001",
            "title": "Principal DPDK Kernel Engineer",
            "location": "Canada",
            "remoteType": "Remote",
            "jobDescription": "<p>DPDK, C++ and Linux kernel packet processing.</p>",
        }
    }
    detail_requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/jobs"):
            return httpx.Response(200, json=list_payload)
        detail_requests.append(path)
        if "JR2000001" in path:
            return httpx.Response(200, json=detail_payload)
        return httpx.Response(404, json={})

    http_client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        max_retries=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'remote_reuse.db'}",
        http_client=http_client,
        enable_background_workers=False,
    )

    def _state(client: TestClient) -> tuple[Job, UserJobState]:
        with client.app.state.session_factory() as session:
            job = session.scalar(
                select(Job).where(Job.company_id == "nvidia", Job.external_id == "JR2000001")
            )
            assert job is not None
            state = session.scalar(select(UserJobState).where(UserJobState.job_id == job.id))
            assert state is not None
            session.expunge_all()
            return job, state

    try:
        with TestClient(app) as client:
            first = client.post(
                "/api/v1/expeditions", json={"company_ids": ["nvidia"], "max_batch": 25}
            )
            assert first.status_code == 201
            assert len(detail_requests) == 1
            job, state = _state(client)
            assert job.workplace_type == "remote"
            assert state.triage_status == "pending_flare"
            assert state.matched_territories_json == ["remote_canada"]

            detail_requests.clear()
            second = client.post(
                "/api/v1/expeditions", json={"company_ids": ["nvidia"], "max_batch": 25}
            )
            assert second.status_code == 201
            assert detail_requests == []
            job_after, state_after = _state(client)
            assert job_after.workplace_type == "remote"
            assert state_after.triage_status == "pending_flare"
            assert state_after.matched_territories_json == ["remote_canada"]
    finally:
        http_client.close()


def test_workday_circuit_breaker_and_detail_abort_and_single_company_probe(
    tmp_path: Path,
) -> None:
    workday_list = _load_json("workday_list.json")
    greenhouse_list = _load_json("greenhouse_list.json")
    greenhouse_detail = _load_json("greenhouse_detail.json")
    calls_by_host: dict[str, int] = {}
    detail_calls_by_host: dict[str, int] = {}
    ciena_blocked = False

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        path = request.url.path
        calls_by_host[host] = calls_by_host.get(host, 0) + 1

        if host == "bb.wd3.myworkdayjobs.com":
            return httpx.Response(
                429,
                text="<html>challenge</html>",
                headers={"cf-mitigated": "challenge"},
            )
        if host == "broadcom.wd1.myworkdayjobs.com":
            return httpx.Response(429, text="Too Many Requests")
        if host == "ciena.wd5.myworkdayjobs.com":
            if ciena_blocked:
                return httpx.Response(429, text="Too Many Requests")
            if path.endswith("/jobs"):
                return httpx.Response(200, json=workday_list)
            detail_calls_by_host[host] = detail_calls_by_host.get(host, 0) + 1
            # 1st Workday detail call hits 429 -> remaining detail calls for ciena abort
            return httpx.Response(429, text="Too Many Requests")
        if host == "nvidia.wd5.myworkdayjobs.com":
            return httpx.Response(200, json=workday_list)
        if host == "boards-api.greenhouse.io":
            if path == "/v1/boards/cloudflare/jobs":
                return httpx.Response(200, json=greenhouse_list)
            if path == "/v1/boards/cloudflare/jobs/6012346":
                return httpx.Response(200, json=greenhouse_detail)
        return httpx.Response(404, json={})

    http_client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        workday_min_interval_seconds=0.0,
        workday_cooldown_seconds=900.0,
        workday_circuit_threshold=2,
        max_retries=2,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'circuit.db'}",
        http_client=http_client,
        enable_background_workers=False,
    )
    try:
        with TestClient(app) as client:
            for cid, tenant, wd, site in (
                ("blackberry", "bb", "wd3", "BlackBerry"),
                ("broadcom", "broadcom", "wd1", "External_Career"),
            ):
                upd = client.patch(
                    f"/api/v1/companies/{cid}",
                    json={
                        "connector_config_json": {
                            "tenant": tenant,
                            "wd_instance": wd,
                            "site": site,
                            "limit": 20,
                            "max_pages": 1,
                        },
                    },
                )
                assert upd.status_code == 200

            # Tier 1 + serialized detail abort: bb.wd3 fails, ciena still lists
            # and aborts after 1st detail 429 (not 3 detail calls).
            exp1 = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["blackberry", "ciena"], "max_batch": 25},
            )
            assert exp1.status_code == 201
            assert detail_calls_by_host.get("ciena.wd5.myworkdayjobs.com") == 1
            exp1_errs = exp1.json()["errors"]
            assert "blackberry" in exp1_errs
            assert "cf-mitigated: challenge" in exp1_errs["blackberry"]
            assert any(k.startswith("ciena:") for k in exp1_errs)

            # Now 2 distinct Workday hosts (bb.wd3 + ciena.wd5) failed -> shared circuit open!
            # Subsequent expedition skips broadcom and nvidia with 0 calls, while cloudflare runs.
            calls_before = dict(calls_by_host)
            exp2 = client.post(
                "/api/v1/expeditions",
                json={
                    "company_ids": ["broadcom", "cloudflare", "nvidia"],
                    "max_batch": 25,
                },
            )
            assert exp2.status_code == 201
            assert calls_by_host.get("broadcom.wd1.myworkdayjobs.com", 0) == calls_before.get(
                "broadcom.wd1.myworkdayjobs.com", 0
            )
            assert calls_by_host.get("nvidia.wd5.myworkdayjobs.com", 0) == calls_before.get(
                "nvidia.wd5.myworkdayjobs.com", 0
            )
            assert calls_by_host.get("boards-api.greenhouse.io", 0) > calls_before.get(
                "boards-api.greenhouse.io", 0
            )
            assert "Circuit open for myworkdayjobs.com" in exp2.json()["errors"]["broadcom"]
            assert "Circuit open for myworkdayjobs.com" in exp2.json()["errors"]["nvidia"]

            # Bulk company check honors open circuit (0 calls to ciena)
            ciena_calls_before = calls_by_host.get("ciena.wd5.myworkdayjobs.com", 0)
            bulk_chk = client.post(
                "/api/v1/companies/check",
                json={"company_ids": ["blackberry", "ciena"]},
            )
            assert bulk_chk.status_code == 200
            assert calls_by_host.get("ciena.wd5.myworkdayjobs.com", 0) == ciena_calls_before
            assert all(item["ok"] is False for item in bulk_chk.json()["results"])

            # Single-company check probes past circuit and clears ciena cooldown on 200 OK
            single_chk = client.post(
                "/api/v1/companies/check",
                json={"company_ids": ["ciena"]},
            )
            assert single_chk.status_code == 200
            assert single_chk.json()["results"][0]["ok"] is True
            assert calls_by_host["ciena.wd5.myworkdayjobs.com"] == ciena_calls_before + 1
    finally:
        http_client.close()


def test_company_parse_url_endpoint_all_supported_and_invalid(tmp_path: Path) -> None:
    cases = [
        (
            "https://boards.greenhouse.io/cloudflare",
            "greenhouse",
            {"board_token": "cloudflare"},
            False,
        ),
        ("https://jobs.lever.co/palantir", "lever", {"site": "palantir"}, False),
        ("https://jobs.ashbyhq.com/anthropic", "ashby", {"job_board_name": "anthropic"}, False),
        (
            "https://jobs.smartrecruiters.com/AristaNetworks",
            "smartrecruiters",
            {"company_identifier": "AristaNetworks"},
            False,
        ),
        (
            "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite",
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
            "https://vhr-genband.wd1.myworkdayjobs.com/en-US/ribboncareers",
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
            "https://wd5.myworkdaysite.com/en-US/recruiting/guidewire/external",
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
            "https://fa-extu-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/requisitions",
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
            "https://jobs.apple.com/en-us/search?search=kernel",
            "apple",
            {"locale": "en-us", "queries": ["kernel"], "max_pages": 3},
            True,
        ),
        (
            "https://www.amazon.jobs/en/search?base_query=networking",
            "amazon",
            {"query": "networking", "max_pages": 3, "result_limit": 100},
            True,
        ),
        (
            "https://ats.rippling.com/todyl-inc",
            "rippling",
            {"slug": "todyl-inc"},
            False,
        ),
        (
            "https://recruiting2.ultipro.com/PRO1053PROC/JobBoard/d6eed263-4950-420d-b9f8-5b1a441c931e/",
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
            "google_careers",
            {"query": "", "employer": "", "max_jobs": 500},
            True,
        ),
    ]
    for client in _create_test_client(tmp_path):
        for url, expected_type, expected_cfg, expected_broad in cases:
            resp = client.post("/api/v1/companies/parse-url", json={"url": url})
            assert resp.status_code == 200
            body = resp.json()
            assert body["connector_type"] == expected_type
            assert body["connector_config_json"] == expected_cfg
            assert body["broad_portal"] is expected_broad
            assert body["id"]
            assert body["name"]

        invalid = client.post(
            "/api/v1/companies/parse-url",
            json={"url": "https://example.com/careers"},
        )
        assert invalid.status_code == 422
        assert "Unsupported career URL host" in invalid.json()["detail"]

        missing_site = client.post(
            "/api/v1/companies/parse-url",
            json={
                "url": "https://fa-extu-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/requisitions"
            },
        )
        assert missing_site.status_code == 422
        assert "Oracle Recruiting Cloud" in missing_site.json()["detail"]


def test_company_test_endpoint_stateless_and_error_handling(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path, apple_forbidden=True):
        before_companies = client.get("/api/v1/companies").json()

        ok_resp = client.post(
            "/api/v1/companies/test",
            json={
                "connector_type": "greenhouse",
                "connector_config_json": {"board_token": "cloudflare"},
            },
        )
        assert ok_resp.status_code == 200
        ok_body = ok_resp.json()
        assert ok_body["ok"] is True
        assert ok_body["sample_count"] == 2
        assert "Greenhouse" in ok_body["note"]
        assert ok_body["error"] is None

        fail_resp = client.post(
            "/api/v1/companies/test",
            json={
                "connector_type": "apple",
                "connector_config_json": {"locale": "en-us", "queries": ["systems"]},
            },
        )
        assert fail_resp.status_code == 200
        fail_body = fail_resp.json()
        assert fail_body["ok"] is False
        assert fail_body["sample_count"] == 0
        assert "403" in (fail_body["error"] or "")

        missing_cfg_resp = client.post(
            "/api/v1/companies/test",
            json={"connector_type": "greenhouse", "connector_config_json": {}},
        )
        assert missing_cfg_resp.status_code == 200
        missing_body = missing_cfg_resp.json()
        assert missing_body["ok"] is False
        assert "board_token" in (missing_body["error"] or "")

        oracle_resp = client.post(
            "/api/v1/companies/test",
            json={
                "connector_type": "oracle_recruiting",
                "connector_config_json": {
                    "host": "fa-extu-saasfaprod1.fa.ocs.oraclecloud.com",
                    "site_number": "CX_1",
                },
            },
        )
        assert oracle_resp.status_code == 200
        oracle_body = oracle_resp.json()
        assert oracle_body["ok"] is True
        assert oracle_body["sample_count"] == 2
        assert "Oracle Recruiting Cloud" in oracle_body["note"]

        eightfold_resp = client.post(
            "/api/v1/companies/test",
            json={
                "connector_type": "eightfold",
                "connector_config_json": {
                    "host": "apply.careers.microsoft.com",
                    "domain": "microsoft.com",
                },
            },
        )
        assert eightfold_resp.status_code == 200
        eightfold_body = eightfold_resp.json()
        assert eightfold_body["ok"] is True
        assert eightfold_body["sample_count"] == 10
        assert "Eightfold" in eightfold_body["note"]

        unsupported_resp = client.post(
            "/api/v1/companies/test",
            json={"connector_type": "unknown_ats", "connector_config_json": {}},
        )
        assert unsupported_resp.status_code == 422
        for connector in (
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
        ):
            assert connector in unsupported_resp.text

        for ctype, cfg in (
            ("rippling", {"slug": "todyl-inc"}),
            ("comeet", {"company_uid": "72.006", "token": "PUBLIC_TOKEN"}),
            (
                "ukg_pro",
                {
                    "host": "recruiting2.ultipro.com",
                    "tenant": "PRO1053PROC",
                    "board_id": "d6eed263-4950-420d-b9f8-5b1a441c931e",
                },
            ),
            ("google_careers", {"max_jobs": 50}),
            (
                "eightfold",
                {
                    "host": "netapp.eightfold.ai",
                    "domain": "netapp.com",
                    "api_mode": "apply_v2",
                },
            ),
        ):
            test_resp = client.post(
                "/api/v1/companies/test",
                json={"connector_type": ctype, "connector_config_json": cfg},
            )
            assert test_resp.status_code == 200
            assert test_resp.json()["ok"] is True

        after_companies = client.get("/api/v1/companies").json()
        assert after_companies == before_companies


def test_company_create_accepts_new_platform_connectors(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        oracle_resp = client.post(
            "/api/v1/companies",
            json={
                "id": "oracle-demo",
                "name": "Oracle Demo",
                "connector_type": "oracle_recruiting",
                "connector_config_json": {
                    "host": "fa-extu-saasfaprod1.fa.ocs.oraclecloud.com",
                    "site_number": "CX_1",
                    "search_text": "",
                    "limit": 100,
                    "max_pages": 5,
                },
            },
        )
        assert oracle_resp.status_code == 201
        assert oracle_resp.json()["connector_type"] == "oracle_recruiting"
        assert oracle_resp.json()["connector_config_json"]["site_number"] == "CX_1"

        eightfold_resp = client.post(
            "/api/v1/companies",
            json={
                "id": "eightfold-demo",
                "name": "Eightfold Demo",
                "connector_type": "eightfold",
                "connector_config_json": {
                    "host": "apply.careers.microsoft.com",
                    "domain": "microsoft.com",
                    "search_text": "",
                    "location": "",
                    "max_pages": 5,
                },
            },
        )
        assert eightfold_resp.status_code == 201
        assert eightfold_resp.json()["connector_type"] == "eightfold"
        assert eightfold_resp.json()["connector_config_json"]["domain"] == "microsoft.com"

        for cid, ctype, cfg in (
            ("rippling-demo", "rippling", {"slug": "todyl-inc"}),
            ("comeet-demo", "comeet", {"company_uid": "72.006", "token": "DEMO_TOK"}),
            (
                "ukg-demo",
                "ukg_pro",
                {
                    "host": "recruiting2.ultipro.com",
                    "tenant": "PRO1053PROC",
                    "board_id": "d6eed263-4950-420d-b9f8-5b1a441c931e",
                },
            ),
            ("google-demo", "google_careers", {"max_jobs": 250}),
            (
                "netapp-demo",
                "eightfold",
                {
                    "host": "netapp.eightfold.ai",
                    "domain": "netapp.com",
                    "api_mode": "apply_v2",
                },
            ),
        ):
            resp = client.post(
                "/api/v1/companies",
                json={
                    "id": cid,
                    "name": cid,
                    "connector_type": ctype,
                    "connector_config_json": cfg,
                },
            )
            assert resp.status_code == 201
            assert resp.json()["connector_type"] == ctype


def test_delete_company_cascades_ingested_jobs(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        exp = client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["apple"], "max_batch": 25},
        )
        assert exp.status_code == 201
        assert exp.json()["ready_for_flare"] == 2

        apple_jobs_before = client.get("/api/v1/jobs?company_id=apple").json()
        assert apple_jobs_before["total"] >= 2

        deleted = client.delete("/api/v1/companies/apple")
        assert deleted.status_code == 204

        companies_after = client.get("/api/v1/companies").json()
        assert "apple" not in {c["id"] for c in companies_after}

        apple_jobs_after = client.get("/api/v1/jobs?company_id=apple").json()
        assert apple_jobs_after["total"] == 0

        missing_again = client.delete("/api/v1/companies/apple")
        assert missing_again.status_code == 404


def test_serpapi_api_secret_rejection_isolation_and_cooldown(
    tmp_path: Path, monkeypatch: Any
) -> None:
    from outwall.config import get_settings
    from outwall.models import Expedition

    serpapi_page1 = _load_json("serpapi_google_jobs_page1.json")
    apple_search = _load_json("apple_search.json")
    apple_detail = _load_json("apple_detail.json")
    serpapi_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal serpapi_calls
        if request.url.host == "serpapi.com" and request.url.path == "/search.json":
            serpapi_calls += 1
            return httpx.Response(200, json=serpapi_page1)
        if request.url.host == "jobs.apple.com":
            if request.url.path == "/api/v1/search":
                body = json.loads(request.content.decode("utf-8"))
                if body.get("page") == 1 and body.get("query") == "systems":
                    return httpx.Response(200, json=apple_search)
                return httpx.Response(200, json={"res": {"searchResults": []}})
            if request.url.path == "/api/v1/jobDetails/200581001":
                return httpx.Response(200, json=apple_detail)
        return httpx.Response(404, json={"error": "not found"})

    db_path = tmp_path / "serpapi_integration.db"
    http_client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        max_retries=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(
        database_url=f"sqlite+pysqlite:///{db_path}",
        http_client=http_client,
    )
    monkeypatch.setenv("OUTWALL_SERPAPI_API_KEY", "")
    get_settings.cache_clear()

    try:
        with TestClient(app) as client:
            # 422 rejection of api_key on POST create, POST /test, and PATCH (with/without type)
            bad_create = client.post(
                "/api/v1/companies",
                json={
                    "id": "serpapi-bad",
                    "name": "SerpApi Bad",
                    "connector_type": "serpapi_google_jobs",
                    "connector_config_json": {"query": "AMD", "api_key": "secret"},
                },
            )
            assert bad_create.status_code == 422
            assert "OUTWALL_SERPAPI_API_KEY" in bad_create.text

            bad_test = client.post(
                "/api/v1/companies/test",
                json={
                    "connector_type": "serpapi_google_jobs",
                    "connector_config_json": {"query": "AMD", "API_KEY": "secret"},
                },
            )
            assert bad_test.status_code == 422
            assert "OUTWALL_SERPAPI_API_KEY" in bad_test.text

            bad_patch_no_type = client.patch(
                "/api/v1/companies/amd",
                json={"connector_config_json": {"query": "AMD", "api_key": "secret"}},
            )
            assert bad_patch_no_type.status_code == 422
            assert "OUTWALL_SERPAPI_API_KEY" in bad_patch_no_type.text

            bad_patch_with_type = client.patch(
                "/api/v1/companies/amd",
                json={
                    "connector_type": "serpapi_google_jobs",
                    "connector_config_json": {"query": "AMD", "api_key": "secret"},
                },
            )
            assert bad_patch_with_type.status_code == 422

            # Missing OUTWALL_SERPAPI_API_KEY isolates amd error while apple succeeds
            exp_missing = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["amd", "apple"], "max_batch": 10},
            )
            assert exp_missing.status_code == 201
            exp_missing_body = exp_missing.json()
            assert serpapi_calls == 0
            assert "amd" in exp_missing_body["errors"]
            assert "OUTWALL_SERPAPI_API_KEY" in exp_missing_body["errors"]["amd"]
            assert "apple" not in exp_missing_body["errors"]
            assert exp_missing_body["raw_fetched"] > 0

            # Now configure key -> prior failed run does NOT block immediate retry
            monkeypatch.setenv("OUTWALL_SERPAPI_API_KEY", "sk_live_test_key")
            get_settings.cache_clear()

            # Health check (/check) does NOT consume expedition cooldown
            chk = client.post("/api/v1/companies/check", json={"company_ids": ["amd"]})
            assert chk.status_code == 200
            assert chk.json()["results"][0]["ok"] is True
            assert serpapi_calls == 1

            # First expedition after check still runs (1 more call)
            exp1 = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["amd"], "max_batch": 10},
            )
            assert exp1.status_code == 201
            assert exp1.json()["errors"] == {}
            assert exp1.json()["raw_fetched"] == 2
            assert serpapi_calls == 2

            # Immediate second expedition is skipped by min_refresh_hours=24
            exp2 = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["amd"], "max_batch": 10},
            )
            assert exp2.status_code == 201
            exp2_body = exp2.json()
            assert exp2_body["errors"] == {}
            assert exp2_body["raw_fetched"] == 0
            assert serpapi_calls == 2
            with app.state.session_factory() as session:
                row = session.get(Expedition, exp2_body["id"])
                assert row is not None
                assert (row.stats_json or {}).get("skipped_cooldown") == ["amd"]
                # Backdate exp1 finished_at by 25 hours so cooldown expires
                first_exp = session.get(Expedition, exp1.json()["id"])
                assert first_exp is not None
                first_exp.finished_at = datetime.now(UTC) - timedelta(hours=25)
                session.commit()

            # After cooldown expires, expedition fetches again
            exp3 = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["amd"], "max_batch": 10},
            )
            assert exp3.status_code == 201
            assert exp3.json()["errors"] == {}
            assert exp3.json()["raw_fetched"] == 2
            assert serpapi_calls == 3

            # Confirm stateless /test works when key is configured
            ok_test = client.post(
                "/api/v1/companies/test",
                json={
                    "connector_type": "serpapi_google_jobs",
                    "connector_config_json": {
                        "query": "AMD software engineer",
                        "company_match": "AMD, Advanced Micro Devices",
                    },
                },
            )
            assert ok_test.status_code == 200
            assert ok_test.json()["ok"] is True
            assert ok_test.json()["sample_count"] == 2
    finally:
        http_client.close()
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# Slice 13: posted_at persistence, posted_desc sort, and bulk dismiss
# ---------------------------------------------------------------------------


def test_expedition_persists_posted_at_and_keeps_known_value_on_none(
    tmp_path: Path,
) -> None:
    list_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal list_calls
        if request.url.path == "/en/search.json":
            list_calls += 1
            row: dict[str, object] = {
                "id_icims": "amz-posted-1",
                "title": "Kernel Networking Engineer",
                "locations": ["Toronto, ON, Canada"],
                "description": "<p>C++ Linux kernel networking</p>",
                "job_path": "/en/jobs/amz-posted-1",
            }
            if list_calls == 1:
                row["posted_date"] = "December 11, 2026"
            return httpx.Response(200, json={"hits": 1, "jobs": [row]})
        return httpx.Response(404, json={})

    http_client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        max_retries=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'posted_at.db'}",
        http_client=http_client,
        enable_background_workers=False,
    )
    try:
        with TestClient(app) as client:
            first = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["amazon"], "max_batch": 25},
            )
            assert first.status_code == 201
            with client.app.state.session_factory() as session:
                job = session.scalar(
                    select(Job).where(
                        Job.company_id == "amazon",
                        Job.external_id == "amz-posted-1",
                    )
                )
                assert job is not None
                assert job.posted_date == "December 11, 2026"
                assert job.posted_at is not None
                assert job.posted_at.replace(tzinfo=None) == datetime(2026, 12, 11)

            second = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["amazon"], "max_batch": 25},
            )
            assert second.status_code == 201
            with client.app.state.session_factory() as session:
                job = session.scalar(
                    select(Job).where(
                        Job.company_id == "amazon",
                        Job.external_id == "amz-posted-1",
                    )
                )
                assert job is not None
                assert job.posted_date is None
                assert job.posted_at is not None
                assert job.posted_at.replace(tzinfo=None) == datetime(2026, 12, 11)
    finally:
        http_client.close()


def test_expedition_persists_workday_detail_posted_date_and_posted_at(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/jobs"):
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "jobPostings": [
                        {
                            "title": "Senior Networking Systems Architect",
                            "externalPath": "/job/CA/Role_JR9",
                            "locationsText": "Toronto, ON, Canada",
                            "bulletFields": ["JR9"],
                        }
                    ],
                },
            )
        if "JR9" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "jobPostingInfo": {
                        "id": "JR9",
                        "title": "Senior Networking Systems Architect",
                        "location": "Toronto, ON, Canada",
                        "additionalLocations": [],
                        "postedOn": "Posted 2 Days Ago",
                        "jobDescription": "<p>C++ Linux kernel networking eBPF DPDK</p>",
                    }
                },
            )
        return httpx.Response(404, json={})

    http_client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        max_retries=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'workday_posted.db'}",
        http_client=http_client,
        enable_background_workers=False,
    )
    try:
        with TestClient(app) as client:
            before = datetime.now(UTC).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            resp = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["nvidia"], "max_batch": 25},
            )
            after = datetime.now(UTC).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            assert resp.status_code == 201
            with client.app.state.session_factory() as session:
                job = session.scalar(
                    select(Job).where(
                        Job.company_id == "nvidia",
                        Job.external_id == "JR9",
                    )
                )
                assert job is not None
                assert job.posted_date == "Posted 2 Days Ago"
                assert job.posted_at is not None
                allowed = {
                    before - timedelta(days=2),
                    after - timedelta(days=2),
                }
                assert job.posted_at.replace(tzinfo=UTC) in allowed
    finally:
        http_client.close()


def test_jobs_posted_desc_sort_and_posted_at_payload(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        job_rows = [
            ("job-undated-new", None, None, datetime(2026, 12, 12), 10),
            ("job-undated-old", None, None, datetime(2026, 12, 10), 50),
            (
                "job-dated-new",
                "2026-12-11",
                datetime(2026, 12, 11),
                datetime(2026, 12, 11),
                20,
            ),
            (
                "job-tie-first-new",
                "2026-12-09",
                datetime(2026, 12, 9),
                datetime(2026, 12, 13),
                30,
            ),
            (
                "job-tie-first-old",
                "2026-12-09",
                datetime(2026, 12, 9),
                datetime(2026, 12, 9),
                40,
            ),
            (
                "job-dated-old",
                "2026-12-05",
                datetime(2026, 12, 5),
                datetime(2026, 12, 5),
                90,
            ),
        ]
        with client.app.state.session_factory() as session:
            for job_id, posted_date, posted_at, first_seen, pre_score in job_rows:
                session.add(
                    Job(
                        id=job_id,
                        company_id="apple",
                        external_id=f"ext-{job_id}",
                        title=f"Role {job_id}",
                        location_raw="Toronto, ON",
                        locations_json=["Toronto, ON"],
                        url=f"https://example.test/{job_id}",
                        posted_date=posted_date,
                        posted_at=posted_at,
                        first_seen_at=first_seen,
                        last_seen_at=datetime(2026, 12, 15, 12, 0),
                    )
                )
                session.add(
                    UserJobState(
                        id=f"state-{job_id}",
                        user_id="local-default",
                        job_id=job_id,
                        triage_status="scored",
                        flare="amber",
                        pre_score=pre_score,
                        salary_status="unlisted",
                    )
                )
            session.commit()

        expected_posted = [
            "job-undated-new",
            "job-undated-old",
            "job-dated-new",
            "job-tie-first-new",
            "job-tie-first-old",
            "job-dated-old",
        ]
        collected: list[str] = []
        for offset in (0, 2, 4):
            resp = client.get(
                "/api/v1/jobs",
                params={"sort": "posted_desc", "limit": 2, "offset": offset},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["total"] == 6
            assert data["limit"] == 2
            assert data["offset"] == offset
            collected.extend(item["id"] for item in data["items"])
        assert collected == expected_posted
        assert len(set(collected)) == 6

        first_page = client.get(
            "/api/v1/jobs", params={"sort": "posted_desc", "limit": 2}
        ).json()
        assert first_page["items"][0]["id"] == "job-undated-new"
        assert first_page["items"][0]["posted_at"] is None
        dated_page = client.get(
            "/api/v1/jobs",
            params={"sort": "posted_desc", "limit": 2, "offset": 2},
        ).json()
        dated_new = dated_page["items"][0]
        assert dated_new["id"] == "job-dated-new"
        assert dated_new["posted_at"] == "2026-12-11T00:00:00Z"
        assert dated_new["posted_date"] == "2026-12-11"

        detail_dated = client.get("/api/v1/jobs/job-dated-new").json()
        assert detail_dated["posted_at"] == "2026-12-11T00:00:00Z"
        detail_undated = client.get("/api/v1/jobs/job-undated-new").json()
        assert detail_undated["posted_at"] is None

        expected_score = [
            "job-dated-old",
            "job-undated-old",
            "job-tie-first-old",
            "job-tie-first-new",
            "job-dated-new",
            "job-undated-new",
        ]
        default_resp = client.get("/api/v1/jobs").json()
        assert [item["id"] for item in default_resp["items"]] == expected_score
        score_resp = client.get("/api/v1/jobs", params={"sort": "score"}).json()
        assert [item["id"] for item in score_resp["items"]] == expected_score

        invalid = client.get("/api/v1/jobs", params={"sort": "invalid"})
        assert invalid.status_code == 422


def test_jobs_dismiss_bulk_scope_and_idempotency(tmp_path: Path) -> None:
    for client in _create_test_client(tmp_path):
        with client.app.state.session_factory() as session:
            session.add(
                User(id="other-user", handle="other-user", display_name="Other User")
            )
            session.flush()

            def add_job(
                job_id: str,
                *,
                company_id: str = "apple",
                flare: str = "amber",
                triage_status: str = "scored",
            ) -> None:
                session.add(
                    Job(
                        id=job_id,
                        company_id=company_id,
                        external_id=f"ext-{job_id}",
                        title=f"Role {job_id}",
                        location_raw="Toronto, ON",
                        locations_json=["Toronto, ON"],
                        url=f"https://example.test/{job_id}",
                    )
                )
                session.add(
                    UserJobState(
                        id=f"state-local-{job_id}",
                        user_id="local-default",
                        job_id=job_id,
                        triage_status=triage_status,
                        flare=flare,
                        pre_score=50,
                        salary_status="unlisted",
                    )
                )

            for idx in range(55):
                add_job(f"bulk-a-{idx}")
            add_job("bulk-cf-amber", company_id="cloudflare")
            add_job("bulk-saved", triage_status="saved")
            add_job("bulk-applied", triage_status="applied")
            add_job("bulk-green", flare="green")
            session.add(
                UserJobState(
                    id="state-other-bulk-a-0",
                    user_id="other-user",
                    job_id="bulk-a-0",
                    triage_status="scored",
                    flare="amber",
                    pre_score=50,
                    salary_status="unlisted",
                )
            )
            session.commit()

        before_total = client.get(
            "/api/v1/jobs",
            params={"flare": "amber", "triage_status": "scored"},
        ).json()["total"]
        assert before_total == 56

        unscoped = client.post("/api/v1/jobs/dismiss-bulk")
        assert unscoped.status_code == 400
        blank_search = client.post(
            "/api/v1/jobs/dismiss-bulk", params={"search": "   "}
        )
        assert blank_search.status_code == 400
        bad_salary = client.post(
            "/api/v1/jobs/dismiss-bulk", params={"salary_status": "invalid"}
        )
        assert bad_salary.status_code == 422
        bad_workplace = client.post(
            "/api/v1/jobs/dismiss-bulk", params={"workplace_type": "invalid"}
        )
        assert bad_workplace.status_code == 422

        with client.app.state.session_factory() as session:
            states = session.scalars(
                select(UserJobState).where(
                    UserJobState.user_id == "local-default",
                    UserJobState.flare == "amber",
                )
            ).all()
            by_job = {state.job_id: state for state in states}
            for idx in range(55):
                state = by_job[f"bulk-a-{idx}"]
                assert state.triage_status == "scored"
                assert state.status_updated_at is None
            assert by_job["bulk-cf-amber"].triage_status == "scored"
            assert by_job["bulk-cf-amber"].status_updated_at is None
            assert by_job["bulk-saved"].triage_status == "saved"
            assert by_job["bulk-applied"].triage_status == "applied"

        dismissed = client.post(
            "/api/v1/jobs/dismiss-bulk",
            params={
                "flare": "amber",
                "triage_status": "scored",
                "company_id": "apple",
            },
        )
        assert dismissed.status_code == 200
        assert dismissed.json() == {"dismissed": 55}

        with client.app.state.session_factory() as session:
            for idx in range(55):
                state = session.scalar(
                    select(UserJobState).where(
                        UserJobState.user_id == "local-default",
                        UserJobState.job_id == f"bulk-a-{idx}",
                    )
                )
                assert state is not None
                assert state.triage_status == "dismissed"
                assert state.status_updated_at is not None
            other = session.scalar(
                select(UserJobState).where(
                    UserJobState.user_id == "other-user",
                    UserJobState.job_id == "bulk-a-0",
                )
            )
            assert other is not None
            assert other.triage_status == "scored"
            assert other.status_updated_at is None
            for job_id, expected in (
                ("bulk-cf-amber", "scored"),
                ("bulk-saved", "saved"),
                ("bulk-applied", "applied"),
                ("bulk-green", "scored"),
            ):
                state = session.scalar(
                    select(UserJobState).where(
                        UserJobState.user_id == "local-default",
                        UserJobState.job_id == job_id,
                    )
                )
                assert state is not None
                assert state.triage_status == expected
                assert state.status_updated_at is None

        after_apple = client.get(
            "/api/v1/jobs",
            params={
                "flare": "amber",
                "triage_status": "scored",
                "company_id": "apple",
            },
        ).json()
        assert after_apple["total"] == 0
        after_all = client.get(
            "/api/v1/jobs",
            params={"flare": "amber", "triage_status": "scored"},
        ).json()
        assert after_all["total"] == 1
        assert after_all["items"][0]["id"] == "bulk-cf-amber"

        repeat = client.post(
            "/api/v1/jobs/dismiss-bulk",
            params={
                "flare": "amber",
                "triage_status": "scored",
                "company_id": "apple",
            },
        )
        assert repeat.status_code == 200
        assert repeat.json() == {"dismissed": 0}


def test_company_and_job_leetcode_flag_filter_bulk_dismiss_and_isolation(
    tmp_path: Path,
) -> None:
    for client in _create_test_client(tmp_path):
        # Default false vs explicit true on company create.
        default_co = client.post(
            "/api/v1/companies",
            json={
                "id": "practical-co",
                "name": "Practical Co",
                "connector_type": "greenhouse",
                "connector_config_json": {"board_token": "practical"},
            },
        )
        assert default_co.status_code == 201
        assert default_co.json()["requires_leetcode"] is False

        lc_co = client.post(
            "/api/v1/companies",
            json={
                "id": "dsa-co",
                "name": "DSA Co",
                "connector_type": "greenhouse",
                "connector_config_json": {"board_token": "dsa"},
                "requires_leetcode": True,
            },
        )
        assert lc_co.status_code == 201
        assert lc_co.json()["requires_leetcode"] is True

        # Seed two jobs in the DB.
        with client.app.state.session_factory() as session:
            for job_id, cid in (("job-lc-1", "dsa-co"), ("job-prac-1", "practical-co")):
                session.add(
                    Job(
                        id=job_id,
                        company_id=cid,
                        external_id=f"ext-{job_id}",
                        title=f"Systems Engineer {job_id}",
                        location_raw="Toronto, ON",
                        locations_json=["Toronto, ON"],
                        url=f"https://example.test/{job_id}",
                    )
                )
                session.add(
                    UserJobState(
                        id=f"state-{job_id}",
                        user_id="local-default",
                        job_id=job_id,
                        triage_status="scored",
                        flare="amber",
                        pre_score=70,
                        salary_status="unlisted",
                    )
                )
            session.add(
                Job(
                    id="job-pending-lc",
                    company_id="dsa-co",
                    external_id="ext-pending-lc",
                    title="Pending LC Role",
                    location_raw="Toronto, ON",
                    locations_json=["Toronto, ON"],
                    url="https://example.test/job-pending-lc",
                )
            )
            session.add(
                UserJobState(
                    id="state-pending-lc",
                    user_id="local-default",
                    job_id="job-pending-lc",
                    triage_status="pending_flare",
                    pre_score=80,
                    salary_status="unlisted",
                )
            )
            session.commit()

        # Summary & detail expose live flag.
        lc_only = client.get("/api/v1/jobs", params={"requires_leetcode": "true"})
        assert lc_only.status_code == 200
        assert {i["id"] for i in lc_only.json()["items"]} == {
            "job-lc-1",
            "job-pending-lc",
        }
        assert all(i["requires_leetcode"] is True for i in lc_only.json()["items"])

        non_lc = client.get("/api/v1/jobs", params={"requires_leetcode": "false"})
        assert non_lc.status_code == 200
        assert [i["id"] for i in non_lc.json()["items"]] == ["job-prac-1"]
        assert non_lc.json()["items"][0]["requires_leetcode"] is False

        assert client.get("/api/v1/jobs", params={"requires_leetcode": "maybe"}).status_code == 422

        detail = client.get("/api/v1/jobs/job-lc-1").json()
        assert detail["requires_leetcode"] is True

        # Pending-batch schema stays isolated (no requires_leetcode required).
        pending = client.get("/api/v1/jobs/pending-batch").json()
        assert pending["count"] == 1
        assert "requires_leetcode" not in pending["items"][0]

        # Toggling company immediately updates job reads and PATCH /status response.
        toggled = client.patch(
            "/api/v1/companies/dsa-co",
            json={"requires_leetcode": False},
        )
        assert toggled.status_code == 200
        assert toggled.json()["requires_leetcode"] is False
        assert client.get("/api/v1/jobs/job-lc-1").json()["requires_leetcode"] is False

        patched = client.patch(
            "/api/v1/jobs/job-lc-1/status",
            json={"notes": "No longer LC"},
        )
        assert patched.status_code == 200
        assert patched.json()["requires_leetcode"] is False

        # Re-enable dsa-co and verify requires_leetcode alone is a valid bulk-dismiss scope.
        client.patch("/api/v1/companies/dsa-co", json={"requires_leetcode": True})
        assert (
            client.post(
                "/api/v1/jobs/dismiss-bulk",
                params={"requires_leetcode": "maybe"},
            ).status_code
            == 422
        )
        bulk = client.post(
            "/api/v1/jobs/dismiss-bulk",
            params={"requires_leetcode": "false"},
        )
        assert bulk.status_code == 200
        assert bulk.json() == {"dismissed": 1}

        remaining_scored = client.get(
            "/api/v1/jobs",
            params={"triage_status": "scored"},
        ).json()
        assert [i["id"] for i in remaining_scored["items"]] == ["job-lc-1"]
