"""End-to-end FastAPI TestClient integration tests for Dossier, scoring, and triage."""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from outwall.config import get_settings
from outwall.connectors import PoliteHttpClient
from outwall.main import create_app
from outwall.models import User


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


def test_dossier_yaml_export_endpoint_round_trip_isolation_and_no_header_io(
    tmp_path: Path,
) -> None:
    expected_keys = [
        "guardrails",
        "archetypes",
        "skills",
        "experience",
        "optional_academic_experience",
        "education",
        "publications",
        "headline",
        "summary",
        "work_authorization",
        "verified_facts",
        "non_experience_guardrails",
        "years_of_experience",
        "yoe_green_max_overage",
        "yoe_amber_max_overage",
    ]
    for client in _create_client(tmp_path):
        missing = client.get("/api/v1/dossier/export-yaml")
        assert missing.status_code == 404
        assert missing.json()["detail"] == "Dossier not configured for current user."
        assert client.get("/api/v1/dossier").status_code == 404

        put = client.put(
            "/api/v1/dossier",
            json={
                "headline": "Staff Systems & Networking Engineer",
                "summary": "Linux kernel networking and DPDK dataplanes.",
                "work_authorization": {
                    "us_citizen": True,
                    "canadian_citizen": False,
                    "us_work_authorized": True,
                    "canada_work_authorized": False,
                    "requires_sponsorship": False,
                    "has_security_clearance": False,
                    "security_clearances": ["Public Trust"],
                    "itar_eligible": False,
                    "notes": "Explicit flags",
                },
                "role_archetypes": [
                    {
                        "name": "Kernel & Data Plane",
                        "description": "Packet processing",
                        "target_titles": ["Staff Network Engineer"],
                        "key_strengths": ["DPDK", "C++"],
                        "priority": 10,
                    }
                ],
                "skills": [
                    {
                        "category": "Systems",
                        "items": [
                            "DPDK (mbuf, memif, eventdev/DSW, trace)",
                            "C++",
                            "eBPF",
                        ],
                    }
                ],
                "experience_highlights": [
                    {
                        "organization": "Acme Silicon",
                        "role": "Staff Systems Engineer",
                        "location": "Vancouver, BC",
                        "period": "2022 - Present",
                        "title_variants": {
                            "telecom": "Senior Packet Systems Engineer",
                            "systems": "Senior Kernel Engineer",
                        },
                        "highlights": ["Designed DPDK packet pipelines"],
                        "technologies": ["C++", "DPDK (mbuf, memif)"],
                    }
                ],
                "verified_facts": [
                    {
                        "category": "performance",
                        "statement": "Achieved 40Gbps line-rate forwarding.",
                        "tags": ["dpdk"],
                        "source": "manual",
                    }
                ],
                "education": [
                    {
                        "degree": "M.A.Sc. Electrical Engineering",
                        "institution": "Pacific Institute of Technology",
                        "location": "Vancouver, BC",
                        "period": "2017 - 2019",
                        "note": "Thesis: Kernel Dataplanes",
                    }
                ],
                "publications": ['Rivera, A. "Zero-Copy Scheduling." NetSys, 2019.'],
                "non_experience_guardrails": [
                    {
                        "skill": "CUDA kernel development",
                        "keywords": ["CUDA"],
                        "reason": "No GPU kernel experience",
                        "require_mandatory_context": True,
                        "do_not_claim": True,
                        "do_not_ask_again": False,
                    }
                ],
                "years_of_experience": 5.75,
                "yoe_green_max_overage": 1,
                "yoe_amber_max_overage": 3,
            },
        )
        assert put.status_code == 200
        original_json = put.json()

        header_path = tmp_path / "resumes" / "local-default_header.json"
        assert not header_path.exists()

        export_first = client.get("/api/v1/dossier/export-yaml")
        assert export_first.status_code == 200
        export_json = export_first.json()
        assert export_json["filename"] == "master_experience.yaml"
        exported_content = export_json["yaml_content"]
        parsed = yaml.safe_load(exported_content)
        assert list(parsed.keys()) == expected_keys
        assert parsed["skills"] == {
            "Systems": ["DPDK (mbuf, memif, eventdev/DSW, trace)", "C++", "eBPF"],
        }
        assert "verified_skills" not in parsed
        assert "contact" not in parsed
        assert "email" not in exported_content.lower()
        assert "phone" not in exported_content.lower()
        assert not header_path.exists()

        export_second = client.get("/api/v1/dossier/export-yaml")
        assert export_second.status_code == 200
        assert export_second.json()["yaml_content"] == exported_content

        imported = client.post(
            "/api/v1/dossier/import-yaml",
            json={"yaml_content": exported_content},
        )
        assert imported.status_code == 200
        imported_json = imported.json()
        for field in (
            "headline",
            "summary",
            "work_authorization",
            "role_archetypes",
            "skills",
            "education",
            "publications",
            "optional_academic_experience",
            "years_of_experience",
            "yoe_green_max_overage",
            "yoe_amber_max_overage",
        ):
            assert imported_json[field] == original_json[field]
        source_exp = original_json["experience_highlights"][0]
        imported_exp = imported_json["experience_highlights"][0]
        for exp_field in (
            "organization",
            "role",
            "location",
            "period",
            "title_variants",
            "highlights",
            "technologies",
        ):
            assert imported_exp[exp_field] == source_exp[exp_field]
        assert imported_exp["id"] == "staff_systems_engineer"
        assert len(imported_exp["bullets"]) == 1
        assert imported_exp["bullets"][0]["variants"]["telecom"] == (
            "Designed DPDK packet pipelines"
        )
        assert imported_json["publication_records"] == [
            {
                "citation": 'Rivera, A. "Zero-Copy Scheduling." NetSys, 2019.',
                "authors": None,
            }
        ]
        assert imported_json["work_authorization"]["us_citizen"] is True
        assert imported_json["work_authorization"]["itar_eligible"] is False
        assert imported_json["work_authorization"]["has_security_clearance"] is False
        assert [
            (fact["category"], fact["statement"], fact["tags"], fact["source"])
            for fact in imported_json["verified_facts"]
        ] == [
            (fact["category"], fact["statement"], fact["tags"], fact["source"])
            for fact in original_json["verified_facts"]
        ]
        assert [
            {key: value for key, value in guardrail.items() if key != "added_at"}
            for guardrail in imported_json["non_experience_guardrails"]
        ] == [
            {key: value for key, value in guardrail.items() if key != "added_at"}
            for guardrail in original_json["non_experience_guardrails"]
        ]
        assert imported_json["source_format"] == "yaml"
        assert not header_path.exists()

        # Per-user isolation: user B cannot export user A's Dossier.
        with client.app.state.session_factory() as db:  # type: ignore[attr-defined]
            db.add(User(id="user-b", handle="user-b", display_name="User B"))
            db.commit()
        client.app.state.default_user_id = "user-b"  # type: ignore[attr-defined]
        assert client.get("/api/v1/dossier/export-yaml").status_code == 404
        put_b = client.put(
            "/api/v1/dossier",
            json={"headline": "User B Headline", "verified_skills": ["Rust"]},
        )
        assert put_b.status_code == 200
        export_b = client.get("/api/v1/dossier/export-yaml")
        assert export_b.status_code == 200
        assert (
            yaml.safe_load(export_b.json()["yaml_content"])["headline"]
            == "User B Headline"
        )
        assert "Staff Systems & Networking Engineer" not in export_b.json()["yaml_content"]

        client.app.state.default_user_id = "local-default"  # type: ignore[attr-defined]
        export_a_again = client.get("/api/v1/dossier/export-yaml")
        assert export_a_again.status_code == 200
        assert export_a_again.json()["yaml_content"] == exported_content
        assert "User B Headline" not in export_a_again.json()["yaml_content"]


def test_dossier_yaml_export_includes_local_header_contact(tmp_path: Path) -> None:
    yaml_body = """
contact:
  name: "Alex Rivera"
  location: "Vancouver, BC"
  phone: "+1-555-010-4444"
  email: "alex.private@example.org"
  linkedin: "linkedin.com/in/alex-rivera-example"
  work_authorization: "Canadian Citizen (TN Eligible)"
  work_authorization_long: "Canadian citizen · Eligible for TN status (USMCA)"
skills:
  systems: ["C++", "DPDK"]
"""
    for client in _create_client(tmp_path):
        imported = client.post(
            "/api/v1/dossier/import-yaml", json={"yaml_content": yaml_body}
        )
        assert imported.status_code == 200
        imported_dump = json.dumps(imported.json())
        for pii in (
            "Alex Rivera",
            "alex.private@example.org",
            "+1-555-010-4444",
            "linkedin.com/in/alex-rivera-example",
        ):
            assert pii not in imported_dump

        header_path = tmp_path / "resumes" / "local-default_header.json"
        assert header_path.is_file()
        header_before = header_path.read_bytes()
        header_json = json.loads(header_before)
        assert header_json["work_authorization"] == "Canadian Citizen (TN Eligible)"
        assert header_json["work_authorization_long"] == (
            "Canadian citizen · Eligible for TN status (USMCA)"
        )

        exported = client.get("/api/v1/dossier/export-yaml")
        assert exported.status_code == 200
        parsed = yaml.safe_load(exported.json()["yaml_content"])
        assert parsed["contact"] == {
            "name": "Alex Rivera",
            "location": "Vancouver, BC",
            "phone": "+1-555-010-4444",
            "email": "alex.private@example.org",
            "linkedin": "linkedin.com/in/alex-rivera-example",
            "work_authorization": "Canadian Citizen (TN Eligible)",
            "work_authorization_long": "Canadian citizen · Eligible for TN status (USMCA)",
        }
        assert list(parsed["contact"].keys()) == [
            "name",
            "location",
            "phone",
            "email",
            "linkedin",
            "work_authorization",
            "work_authorization_long",
        ]
        assert header_path.read_bytes() == header_before
        dossier_json = json.dumps(client.get("/api/v1/dossier").json())
        assert "alex.private@example.org" not in dossier_json
        assert "Alex Rivera" not in dossier_json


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


def test_dossier_yoe_api_rounding_and_validation(tmp_path: Path) -> None:
    gen = _create_client(tmp_path)
    with next(gen) as client:
        # Explicit decimal YoE rounds half-up
        put_ok = client.put(
            "/api/v1/dossier",
            json={
                "headline": "Systems Engineer",
                "years_of_experience": 5.75,
                "yoe_green_max_overage": 2,
                "yoe_amber_max_overage": 4,
            },
        )
        assert put_ok.status_code == 200
        body = put_ok.json()
        assert body["years_of_experience"] == 5.75
        assert body["yoe_green_max_overage"] == 2
        assert body["yoe_amber_max_overage"] == 4
        assert body["effective_years_of_experience"] == 6

        # Auto-compute when override cleared
        put_auto = client.put(
            "/api/v1/dossier",
            json={
                "headline": "Systems Engineer",
                "years_of_experience": None,
                "experience_highlights": [
                    {"role": "Dev II", "period": "Mar 2020 – Oct 2021"},
                    {"role": "Senior Dev", "period": "Oct 2021 – Dec 2025"},
                ],
            },
        )
        assert put_auto.status_code == 200
        assert put_auto.json()["effective_years_of_experience"] == 6

        # No override and no parseable periods -> null
        put_null = client.put(
            "/api/v1/dossier",
            json={"headline": "Systems Engineer", "years_of_experience": None},
        )
        assert put_null.status_code == 200
        assert put_null.json()["effective_years_of_experience"] is None

        # Invalid overage bounds return 422
        assert (
            client.put(
                "/api/v1/dossier",
                json={"yoe_green_max_overage": 5, "yoe_amber_max_overage": 3},
            ).status_code
            == 422
        )
        assert (
            client.put(
                "/api/v1/dossier",
                json={"yoe_green_max_overage": -1, "yoe_amber_max_overage": 4},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/dossier/import-yaml",
                json={
                    "yaml_content": (
                        "headline: X\nyoe_green_max_overage: 6\nyoe_amber_max_overage: 2\n"
                    )
                },
            ).status_code
            == 422
        )


def test_manual_batch_score_enforces_yoe_amber_cap_and_red_override(tmp_path: Path) -> None:
    def ats_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/boards/cloudflare/jobs":
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "id": 2001,
                            "title": "Senior Systems Engineer",
                            "location": {"name": "San Francisco, CA"},
                            "absolute_url": "https://boards.greenhouse.io/cloudflare/jobs/2001",
                            "updated_at": "2026-12-10T00:00:00Z",
                        },
                        {
                            "id": 2002,
                            "title": "Principal Systems Engineer",
                            "location": {"name": "San Francisco, CA"},
                            "absolute_url": "https://boards.greenhouse.io/cloudflare/jobs/2002",
                            "updated_at": "2026-12-10T00:00:00Z",
                        },
                    ]
                },
            )
        if request.url.path == "/v1/boards/cloudflare/jobs/2001":
            return httpx.Response(
                200,
                json={
                    "id": 2001,
                    "title": "Senior Systems Engineer",
                    "location": {"name": "San Francisco, CA"},
                    "content": (
                        "<p>Requirements:<br/>10+ years of software engineering experience "
                        "with C++ and Linux networking. Base salary $195,000 - $265,000.</p>"
                    ),
                },
            )
        if request.url.path == "/v1/boards/cloudflare/jobs/2002":
            return httpx.Response(
                200,
                json={
                    "id": 2002,
                    "title": "Principal Systems Engineer",
                    "location": {"name": "San Francisco, CA"},
                    "content": (
                        "<p>Requirements:<br/>12+ years of distributed networking experience "
                        "with C++ and Linux. Base salary $220,000 - $300,000.</p>"
                    ),
                },
            )
        return httpx.Response(404)

    db_path = tmp_path / "yoe_batch.db"
    ats_client = PoliteHttpClient(
        timeout_seconds=5.0,
        min_interval_seconds=0.0,
        max_retries=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(ats_handler),
    )
    app = create_app(
        database_url=f"sqlite+pysqlite:///{db_path}",
        http_client=ats_client,
        sleep_fn=lambda _sec: None,
    )
    with TestClient(app) as client:
        assert (
            client.put(
                "/api/v1/dossier",
                json={
                    "headline": "Linux Dataplane Engineer",
                    "years_of_experience": 5.75,
                    "yoe_green_max_overage": 2,
                    "yoe_amber_max_overage": 4,
                },
            ).status_code
            == 200
        )
        exp = client.post(
            "/api/v1/expeditions",
            json={"company_ids": ["cloudflare"], "max_batch": 10},
        )
        assert exp.status_code == 201
        pending = client.get("/api/v1/jobs/pending-batch?limit=10").json()["items"]
        by_ext = {item["external_id"]: item["id"] for item in pending}
        j_amber = by_ext["2001"]
        j_red = by_ext["2002"]

        ingest = client.post(
            "/api/v1/jobs/scores",
            json={
                "provider": "manual_batch",
                "model": "test-agent",
                "scores": [
                    {
                        "job_id": j_amber,
                        "score": 88,
                        "flare": "green",
                        "landing_odds": "High",
                        "best_archetype": "Dataplane",
                        "dealbreakers": [],
                        "why_fit": "Strong C++.",
                        "main_gap": "Minor scale gap.",
                        "resume_angle": "Lead with DPDK.",
                    },
                    {
                        "job_id": j_red,
                        "score": 86,
                        "flare": "green",
                        "landing_odds": "High",
                        "best_archetype": "Dataplane",
                        "dealbreakers": [],
                        "why_fit": "Strong C++.",
                        "main_gap": "Minor scale gap.",
                        "resume_angle": "Lead with DPDK.",
                    },
                ],
            },
        )
        assert ingest.status_code == 200
        assert ingest.json()["hard_rule_overrides"] == 2

        d_amber = client.get(f"/api/v1/jobs/{j_amber}").json()
        assert d_amber["flare"] == "amber"
        assert d_amber["landing_odds"] == "Stretch"
        assert d_amber["ai_score"] <= 74

        d_red = client.get(f"/api/v1/jobs/{j_red}").json()
        assert d_red["flare"] == "red"
        assert d_red["landing_odds"] == "Skip"
        assert d_red["ai_score"] <= 35
