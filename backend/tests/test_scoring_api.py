"""End-to-end FastAPI TestClient integration tests for Dossier, scoring, and triage."""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from outwall.config import get_settings
from outwall.connectors import PoliteHttpClient
from outwall.main import create_app


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Generator[None, None, None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _build_ats_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "boards-api.greenhouse.io":
            if request.url.path == "/v1/boards/cloudflare/jobs":
                return httpx.Response(
                    200,
                    json={
                        "jobs": [
                            {
                                "id": 1001,
                                "title": "Staff Linux Networking Engineer",
                                "location": {"name": "San Francisco, CA"},
                                "absolute_url": "https://boards.greenhouse.io/cloudflare/jobs/1001",
                                "updated_at": "2026-12-10T00:00:00Z",
                            },
                            {
                                "id": 1002,
                                "title": "Federal Kernel Security Engineer",
                                "location": {"name": "Seattle, WA"},
                                "absolute_url": "https://boards.greenhouse.io/cloudflare/jobs/1002",
                                "updated_at": "2026-12-10T00:00:00Z",
                            },
                            {
                                "id": 1003,
                                "title": "Principal Telemetry Systems Engineer",
                                "location": {"name": "Vancouver, BC, Canada"},
                                "absolute_url": "https://boards.greenhouse.io/cloudflare/jobs/1003",
                                "updated_at": "2026-12-10T00:00:00Z",
                            },
                        ]
                    },
                )
            if request.url.path == "/v1/boards/cloudflare/jobs/1001":
                return httpx.Response(
                    200,
                    json={
                        "id": 1001,
                        "title": "Staff Linux Networking Engineer",
                        "location": {"name": "San Francisco, CA"},
                        "content": (
                            "<p>Build C++, DPDK, and eBPF packet pipelines. "
                            "Base salary range: $195,000 - $265,000.</p>"
                        ),
                    },
                )
            if request.url.path == "/v1/boards/cloudflare/jobs/1002":
                return httpx.Response(
                    200,
                    json={
                        "id": 1002,
                        "title": "Federal Kernel Security Engineer",
                        "location": {"name": "Seattle, WA"},
                        "content": (
                            "<p>Work on C++ and eBPF telemetry systems. "
                            "Active TS/SCI security clearance required and subject to ITAR.</p>"
                        ),
                    },
                )
            if request.url.path == "/v1/boards/cloudflare/jobs/1003":
                return httpx.Response(
                    200,
                    json={
                        "id": 1003,
                        "title": "Principal Telemetry Systems Engineer",
                        "location": {"name": "Vancouver, BC, Canada"},
                        "content": (
                            "<p>Minimum Qualifications: 5+ years of C++, eBPF, and "
                            "CUDA kernel development.</p>"
                        ),
                    },
                )
        return httpx.Response(404, json={"error": "Not mocked"})

    return httpx.MockTransport(handler)


def _create_client(
    tmp_path: Path,
    *,
    llm_handler: Any | None = None,
) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "scoring_api.db"
    ats_client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        max_retries=1,
        backoff_base_seconds=0.0,
        transport=_build_ats_transport(),
    )
    llm_client = (
        httpx.Client(transport=httpx.MockTransport(llm_handler))
        if llm_handler is not None
        else None
    )
    app = create_app(
        database_url=f"sqlite+pysqlite:///{db_path}",
        http_client=ats_client,
        llm_http_client=llm_client,
        sleep_fn=lambda _sec: None,
    )
    try:
        with TestClient(app) as client:
            yield client
    finally:
        if llm_client is not None:
            llm_client.close()
        ats_client.close()


def test_dossier_crud_and_yaml_import_endpoints(tmp_path: Path) -> None:
    for client in _create_client(tmp_path):
        missing = client.get("/api/v1/dossier")
        assert missing.status_code == 404

        bad_yaml = client.post(
            "/api/v1/dossier/import-yaml",
            json={"yaml_content": "- invalid: [unclosed"},
        )
        assert bad_yaml.status_code == 422

        yaml_body = """
personal_info:
  email: private@example.com
  phone: "555-0199"
headline: "Staff Systems & Networking Engineer"
work_authorization:
  canadian_citizen: true
  us_citizen: false
role_archetypes:
  - name: "Kernel & Data Plane"
    priority: 1
skills:
  systems: ["C++", "DPDK", "eBPF"]
non_experience_guardrails:
  - skill: "CUDA"
    reason: "No GPU kernel experience"
"""
        imported = client.post(
            "/api/v1/dossier/import-yaml",
            json={"yaml_content": yaml_body},
        )
        assert imported.status_code == 200
        imported_json = imported.json()
        assert imported_json["source_format"] == "yaml"
        assert imported_json["skills"] == [
            {"category": "systems", "items": ["C++", "DPDK", "eBPF"]}
        ]
        assert imported_json["verified_skills"] == ["C++", "DPDK", "eBPF"]
        assert "private@example.com" not in json.dumps(imported_json)
        assert get_settings().tailor_output_dir.resolve() == (tmp_path / "resumes").resolve()
        assert (tmp_path / "resumes" / "local-default_header.json").is_file()

        # Empty PATCH -> 422
        assert client.patch("/api/v1/dossier", json={}).status_code == 422

        # Incremental PATCH appends skills, guardrails, verified_facts, and experience
        patched = client.patch(
            "/api/v1/dossier",
            json={
                "skills": [
                    {"category": "systems", "items": ["eBPF", "Linux"]},
                    {"category": "protocols", "items": ["BGP", "RDMA"]},
                ],
                "non_experience_guardrails": [
                    {
                        "skill": "COBOL",
                        "reason": "Mainframe legacy",
                        "do_not_claim": True,
                        "do_not_ask_again": True,
                    }
                ],
                "verified_facts": [
                    {
                        "category": "impact",
                        "statement": "Scaled eBPF packet drop telemetry to 40Gbps NICs.",
                        "tags": ["ebpf"],
                    }
                ],
                "experience_highlights": [
                    {
                        "organization": "NetScale",
                        "role": "Staff Kernel Engineer",
                        "highlights": ["Reduced tail latency by 35%"],
                        "technologies": ["C++", "eBPF"],
                    }
                ],
            },
        )
        assert patched.status_code == 200
        patched_json = patched.json()
        assert patched_json["skills"] == [
            {"category": "systems", "items": ["C++", "DPDK", "eBPF", "Linux"]},
            {"category": "protocols", "items": ["BGP", "RDMA"]},
        ]
        assert patched_json["verified_skills"] == ["C++", "DPDK", "eBPF", "Linux", "BGP", "RDMA"]
        assert [g["skill"] for g in patched_json["non_experience_guardrails"]] == [
            "CUDA",
            "COBOL",
        ]
        assert len(patched_json["verified_facts"]) == 1
        assert len(patched_json["experience_highlights"]) == 1

        updated = client.put(
            "/api/v1/dossier",
            json={
                "headline": "Principal Systems Engineer",
                "work_authorization": {"canadian_citizen": True, "us_citizen": False},
                "role_archetypes": [{"name": "Kernel & Data Plane", "priority": 1}],
                "skills": [{"category": "systems", "items": ["C++", "DPDK", "eBPF", "Linux"]}],
                "non_experience_guardrails": [
                    {"skill": "CUDA", "reason": "No GPU kernel experience"}
                ],
            },
        )
        assert updated.status_code == 200
        assert updated.json()["headline"] == "Principal Systems Engineer"
        assert client.get("/api/v1/dossier").json()["source_format"] == "json"


def test_expedition_scoring_hard_rules_and_error_handling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("OUTWALL_GEMINI_API_KEY", "")

    llm_calls = {"count": 0}

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        llm_calls["count"] += 1
        if llm_calls["count"] == 1:
            return httpx.Response(429, json={"error": "rate limit"})
        body = json.loads(request.content.decode("utf-8"))
        user_prompt = body["contents"][0]["parts"][0]["text"]
        marker = "Evaluate EVERY job in the list below and return one item per job_id:\n"
        jobs_payload = json.loads(user_prompt.split(marker, 1)[1])
        # Return optimistic Green Flare for EVERY job to verify hard-rule overrides
        results = [
            {
                "job_id": item["job_id"],
                "score": 90,
                "flare": "green",
                "landing_odds": "High",
                "best_archetype": "Kernel & Data Plane",
                "dealbreakers": [],
                "why_fit": "Strong C++ and eBPF alignment.",
                "main_gap": "Minor domain ramp.",
                "resume_angle": "Lead with DPDK packet pipelines.",
            }
            for item in jobs_payload
        ]
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps({"results": results})}]}}
                ]
            },
        )

    for client in _create_client(tmp_path, llm_handler=gemini_handler):
        assert (
            client.post("/api/v1/expeditions/nonexistent/score", json={}).status_code == 404
        )

        exp = client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["cloudflare"], "max_batch": 25},
        ).json()
        assert exp["ready_for_flare"] == 3

        # Unsupported provider -> 422
        bad_provider = client.post(
            f"/api/v1/expeditions/{exp['id']}/score",
            json={"provider": "unknown_llm"},
        )
        assert bad_provider.status_code == 422

        # Automated provider without Dossier -> 400
        no_dossier = client.post(
            f"/api/v1/expeditions/{exp['id']}/score",
            json={"provider": "gemini"},
        )
        assert no_dossier.status_code == 400

        # Configure Dossier, still missing GEMINI_API_KEY -> 400 naming env var
        client.put(
            "/api/v1/dossier",
            json={
                "headline": "Staff Systems Engineer",
                "work_authorization": {"canadian_citizen": True, "us_citizen": False},
                "role_archetypes": [{"name": "Kernel & Data Plane", "priority": 1}],
                "verified_skills": ["C++", "DPDK", "eBPF"],
                "non_experience_guardrails": [{"skill": "CUDA"}],
            },
        )
        no_key = client.post(
            f"/api/v1/expeditions/{exp['id']}/score",
            json={"provider": "gemini"},
        )
        assert no_key.status_code == 400
        assert "GEMINI_API_KEY" in no_key.json()["detail"]

        # Provide mocked Gemini key via env and score across 2 chunks (chunk_size=2)
        monkeypatch.setenv("GEMINI_API_KEY", "mock-secret-key")
        get_settings.cache_clear()

        scored_resp = client.post(
            f"/api/v1/expeditions/{exp['id']}/score",
            json={"provider": "gemini", "chunk_size": 2},
        )
        assert scored_resp.status_code == 200
        scored = scored_resp.json()
        assert scored["status"] == "completed"
        assert scored["attempted"] == 3
        assert scored["scored"] == 3
        assert scored["green"] == 1
        assert scored["red"] == 2
        assert scored["hard_rule_overrides"] == 2
        assert scored["chunks_processed"] == 2

        # Filter /api/v1/jobs by flare & landing_odds
        green_jobs = client.get(
            "/api/v1/jobs",
            params={"flare": "green", "landing_odds": "High"},
        ).json()
        assert green_jobs["total"] == 1
        assert green_jobs["items"][0]["external_id"] == "1001"
        assert green_jobs["items"][0]["scoring_provider"] == "gemini"
        assert green_jobs["items"][0]["scored_at"] is not None

        red_jobs = client.get(
            "/api/v1/jobs",
            params={"flare": "red", "landing_odds": "Skip"},
        ).json()
        assert red_jobs["total"] == 2

        exp_detail = client.get(f"/api/v1/expeditions/{exp['id']}").json()
        assert exp_detail["scoring"]["scored"] == 3
        assert exp_detail["scoring"]["hard_rule_overrides"] == 2


def test_manual_batch_score_ingest_and_status_preservation(tmp_path: Path) -> None:
    for client in _create_client(tmp_path):
        client.put(
            "/api/v1/dossier",
            json={
                "headline": "Staff Systems Engineer",
                "work_authorization": {"us_citizen": False},
                "verified_skills": ["C++", "DPDK", "eBPF"],
                "non_experience_guardrails": [{"skill": "CUDA"}],
            },
        )

        exp = client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["cloudflare"], "max_batch": 25},
        ).json()

        manual_prep = client.post(
            f"/api/v1/expeditions/{exp['id']}/score",
            json={"provider": "manual_batch"},
        )
        assert manual_prep.status_code == 200
        prep_json = manual_prep.json()
        assert prep_json["status"] == "awaiting_manual_scores"
        assert len(prep_json["pending_job_ids"]) == 3

        jobs_by_ext = {
            item["external_id"]: item for item in client.get("/api/v1/jobs").json()["items"]
        }
        j1001 = jobs_by_ext["1001"]["id"]
        j1002 = jobs_by_ext["1002"]["id"]

        # Mark j1001 saved with notes first
        assert (
            client.patch(
                f"/api/v1/jobs/{j1001}/status",
                json={"triage_status": "saved", "notes": "Priority target"},
            ).status_code
            == 200
        )

        # Invalid status or empty patch -> 422; unknown job -> 404
        assert (
            client.patch(
                f"/api/v1/jobs/{j1001}/status",
                json={"triage_status": "pending_flare"},
            ).status_code
            == 422
        )
        assert client.patch(f"/api/v1/jobs/{j1001}/status", json={}).status_code == 422
        assert (
            client.patch(
                "/api/v1/jobs/does-not-exist/status",
                json={"triage_status": "dismissed"},
            ).status_code
            == 404
        )

        # Invalid score schema -> 422
        assert (
            client.post(
                "/api/v1/jobs/scores",
                json={
                    "scores": [
                        {
                            "job_id": j1001,
                            "score": 120,
                            "flare": "green",
                            "landing_odds": "High",
                            "best_archetype": "Kernel",
                            "dealbreakers": [],
                            "why_fit": "Fit",
                            "main_gap": "Gap",
                            "resume_angle": "Angle",
                        }
                    ]
                },
            ).status_code
            == 422
        )

        # Valid batch ingest: j1001 keeps 'saved', j1002 overridden to Red Flare, unknown recorded
        ingest_resp = client.post(
            "/api/v1/jobs/scores",
            json={
                "provider": "manual_batch",
                "model": "claude-opus-manual",
                "scores": [
                    {
                        "job_id": j1001,
                        "score": 92,
                        "flare": "green",
                        "landing_odds": "High",
                        "best_archetype": "Kernel & Data Plane",
                        "dealbreakers": [],
                        "why_fit": "Strong C++ and DPDK fit.",
                        "main_gap": "None",
                        "resume_angle": "Emphasize Linux data plane.",
                    },
                    {
                        "job_id": j1002,
                        "score": 88,
                        "flare": "green",
                        "landing_odds": "High",
                        "best_archetype": "Kernel & Data Plane",
                        "dealbreakers": [],
                        "why_fit": "Strong eBPF fit.",
                        "main_gap": "Clearance.",
                        "resume_angle": "Emphasize telemetry.",
                    },
                    {
                        "job_id": "unknown-job-id",
                        "score": 70,
                        "flare": "amber",
                        "landing_odds": "Stretch",
                        "best_archetype": "Kernel",
                        "dealbreakers": [],
                        "why_fit": "Fit",
                        "main_gap": "Gap",
                        "resume_angle": "Angle",
                    },
                ],
            },
        )
        assert ingest_resp.status_code == 200
        ingest_json = ingest_resp.json()
        assert ingest_json["ingested"] == 2
        assert ingest_json["hard_rule_overrides"] == 1
        assert ingest_json["not_found_job_ids"] == ["unknown-job-id"]

        detail_1001 = client.get(f"/api/v1/jobs/{j1001}").json()
        assert detail_1001["triage_status"] == "saved"
        assert detail_1001["notes"] == "Priority target"
        assert detail_1001["flare"] == "green"
        assert detail_1001["status_updated_at"] is not None

        detail_1002 = client.get(f"/api/v1/jobs/{j1002}").json()
        assert detail_1002["triage_status"] == "scored"
        assert detail_1002["flare"] == "red"
        assert detail_1002["landing_odds"] == "Skip"
        assert detail_1002["ai_score"] <= 35

        # Re-running expedition preserves saved status & notes
        client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["cloudflare"], "max_batch": 25},
        )
        assert client.get(f"/api/v1/jobs/{j1001}").json()["triage_status"] == "saved"
