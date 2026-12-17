"""FastAPI TestClient integration tests for Tailor Studio API and job linking."""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from outwall.config import get_settings
from outwall.main import create_app
from outwall.models import Job, TailorSession, User, UserJobState


@pytest.fixture(autouse=True)
def _clear_settings_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[None, None, None]:
    for env_key in (
        "GEMINI_API_KEY",
        "OUTWALL_GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "OUTWALL_OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "OUTWALL_ANTHROPIC_API_KEY",
        "OUTWALL_SCORER_PROVIDER",
        "OUTWALL_TAILOR_PROVIDER",
    ):
        monkeypatch.delenv(env_key, raising=False)
    monkeypatch.setenv("OUTWALL_GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("OUTWALL_TAILOR_PROVIDER", "gemini")
    monkeypatch.setenv("OUTWALL_TAILOR_OUTPUT_DIR", str(tmp_path / "resumes"))
    monkeypatch.setenv("OUTWALL_RESUME_CANDIDATE_NAME", "Jane Doe")
    monkeypatch.setenv("OUTWALL_RESUME_CANDIDATE_EMAIL", "jane@example.com")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _mock_llm_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode("utf-8")
        if "Identify up to 8 high-impact" in body:
            payload = {
                "gaps": [
                    {
                        "skill": "Wireshark",
                        "importance": "high",
                        "jd_context": "Packet inspection with Wireshark",
                        "question": "Have you used Wireshark for packet debugging?",
                    },
                    {
                        "skill": "eBPF",
                        "importance": "medium",
                        "jd_context": "eBPF kernel tracing",
                        "question": "Do you have production eBPF experience?",
                    },
                ]
            }
        else:
            payload = {
                "headline": "Staff Packet Systems Engineer",
                "summary": "Experienced C++ and DPDK systems engineer focused on packet telemetry.",
                "skill_groups": [
                    {"category": "Systems", "items": ["C++", "DPDK", "Wireshark"]}
                ],
                "experience_sections": [
                    {
                        "organization": "CoreNet",
                        "role": "Senior Systems Engineer",
                        "period": "2021 - Present",
                        "bullets": [
                            "Built C++ DPDK packet processors.",
                            "Diagnosed protocol regressions using Wireshark.",
                        ],
                    }
                ],
                "education_lines": ["B.Sc. Computer Engineering"],
                "matched_keywords": ["C++", "DPDK", "Wireshark"],
                "gap_talking_points": [
                    {
                        "skill": "eBPF",
                        "disposition": "adjacent",
                        "talking_point": "Frame Linux kernel socket tracing fundamentals honestly.",
                    }
                ],
            }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    return httpx.MockTransport(handler)


def _seed_jobs(app: object) -> tuple[str, str]:
    session_factory = app.state.session_factory  # type: ignore[attr-defined]
    with session_factory() as db:
        job1 = Job(
            company_id="cloudflare",
            external_id="api-job-1",
            title="Staff Packet Systems Engineer",
            location_raw="San Francisco, CA",
            locations_json=["San Francisco, CA"],
            url="https://boards.greenhouse.io/cloudflare/jobs/api-job-1",
            description_text="C++, DPDK, Wireshark, and eBPF packet engineering.",
        )
        job2 = Job(
            company_id="cloudflare",
            external_id="api-job-2",
            title="Empty JD Engineer",
            location_raw="San Francisco, CA",
            locations_json=["San Francisco, CA"],
            url="https://boards.greenhouse.io/cloudflare/jobs/api-job-2",
            description_text=None,
        )
        db.add_all([job1, job2])
        db.flush()
        db.add_all(
            [
                UserJobState(
                    user_id="local-default",
                    job_id=job1.id,
                    triage_status="scored",
                    flare="green",
                    ai_score=91,
                    landing_odds="High",
                ),
                UserJobState(
                    user_id="local-default",
                    job_id=job2.id,
                    triage_status="scored",
                    flare="amber",
                    ai_score=70,
                    landing_odds="Stretch",
                ),
            ]
        )
        db.add(User(id="other-user", handle="other-user", display_name="Other User"))
        db.commit()
        return job1.id, job2.id


def test_end_to_end_tailor_api_pdf_stream_history_and_apply_link(tmp_path: Path) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'tailor_api.db'}"
    app = create_app(
        database_url=db_url,
        llm_http_client=httpx.Client(transport=_mock_llm_transport()),
        sleep_fn=lambda _s: None,
    )

    with TestClient(app) as client:
        job_id, empty_jd_job_id = _seed_jobs(app)

        # Missing Dossier returns 400
        no_dossier = client.post(f"/api/v1/jobs/{job_id}/tailor/sessions", json={})
        assert no_dossier.status_code == 400

        # Configure Dossier
        put_res = client.put(
            "/api/v1/dossier",
            json={
                "headline": "Systems Engineer",
                "skills": [{"category": "Systems", "items": ["C++", "DPDK"]}],
                "verified_skills": ["C++", "DPDK"],
            },
        )
        assert put_res.status_code == 200

        # Empty JD returns 400; manual_batch returns 400; unknown job returns 404
        assert (
            client.post(f"/api/v1/jobs/{empty_jd_job_id}/tailor/sessions", json={}).status_code
            == 400
        )
        assert (
            client.post(
                f"/api/v1/jobs/{job_id}/tailor/sessions",
                json={"provider": "manual_batch"},
            ).status_code
            == 400
        )
        assert client.post("/api/v1/jobs/missing-job/tailor/sessions", json={}).status_code == 404

        # 1. Start session -> awaiting_gap_answers
        create_res = client.post(f"/api/v1/jobs/{job_id}/tailor/sessions", json={})
        assert create_res.status_code == 201
        created = create_res.json()
        session_id = created["id"]
        assert created["status"] == "awaiting_gap_answers"
        assert [q["skill"] for q in created["gap_questions"]] == ["Wireshark", "eBPF"]
        assert created["pdf_ready"] is False

        # PDF before confirm returns 409 Conflict
        assert client.get(f"/api/v1/tailor/sessions/{session_id}/pdf").status_code == 409

        # Unknown question_id returns 422
        bad_confirm = client.post(
            f"/api/v1/tailor/sessions/{session_id}/confirm",
            json={"answers": [{"question_id": "bad-id", "status": "confirmed"}]},
        )
        assert bad_confirm.status_code == 422

        # 2. Confirm gap answers -> compiles 1-page PDF + interview prep
        confirm_res = client.post(
            f"/api/v1/tailor/sessions/{session_id}/confirm",
            json={
                "answers": [
                    {
                        "question_id": "gap-1",
                        "status": "confirmed",
                        "user_context": "Packet capture triage on NIC drivers",
                        "save_to_dossier": True,
                    },
                    {
                        "question_id": "gap-2",
                        "status": "adjacent",
                        "user_context": "Lab familiarity only",
                    },
                ]
            },
        )
        assert confirm_res.status_code == 200
        confirmed = confirm_res.json()
        assert confirmed["status"] == "completed"
        assert confirmed["page_count"] == 1
        assert confirmed["pdf_ready"] is True
        assert confirmed["pdf_filename"] == "Jane_Doe_Resume.pdf"
        assert "Wireshark" in confirmed["interview_prep"]["matched_keywords"]
        assert confirmed["interview_prep"]["gap_talking_points"][0]["skill"] == "eBPF"

        # 3. GET session detail + PDF inline & download streams
        detail_res = client.get(f"/api/v1/tailor/sessions/{session_id}")
        assert detail_res.status_code == 200
        assert detail_res.json()["id"] == session_id

        inline_pdf = client.get(f"/api/v1/tailor/sessions/{session_id}/pdf")
        assert inline_pdf.status_code == 200
        assert inline_pdf.headers["content-type"] == "application/pdf"
        assert 'inline; filename="Jane_Doe_Resume.pdf"' in inline_pdf.headers["content-disposition"]
        assert inline_pdf.content.startswith(b"%PDF-")

        dl_pdf = client.get(f"/api/v1/tailor/sessions/{session_id}/pdf?download=true")
        assert dl_pdf.status_code == 200
        assert (
            'attachment; filename="Jane_Doe_Resume.pdf"' in dl_pdf.headers["content-disposition"]
        )
        saved_pdf = tmp_path / "check_stream.pdf"
        saved_pdf.write_bytes(dl_pdf.content)
        assert len(PdfReader(str(saved_pdf)).pages) == 1

        # 4. Version history + cross-user isolation
        with app.state.session_factory() as db:
            other_sess = TailorSession(
                user_id="other-user",
                job_id=job_id,
                status="completed",
                provider="gemini",
                model="gemini-2.5-flash",
            )
            db.add(other_sess)
            db.commit()
            other_session_id = other_sess.id

        history_res = client.get(f"/api/v1/jobs/{job_id}/tailor/sessions")
        assert history_res.status_code == 200
        assert [s["id"] for s in history_res.json()] == [session_id]
        assert client.get(f"/api/v1/tailor/sessions/{other_session_id}").status_code == 404
        assert client.get(f"/api/v1/tailor/sessions/{other_session_id}/pdf").status_code == 404

        # 5. Mark Applied linking applied_tailor_session_id (and reject wrong job/owner)
        wrong_user_patch = client.patch(
            f"/api/v1/jobs/{job_id}/status",
            json={"triage_status": "applied", "applied_tailor_session_id": other_session_id},
        )
        assert wrong_user_patch.status_code == 404

        # Create a session on empty_jd_job_id directly in DB to verify cross-job 422
        with app.state.session_factory() as db:
            other_job_sess = TailorSession(
                user_id="local-default",
                job_id=empty_jd_job_id,
                status="completed",
                provider="gemini",
                model="gemini-2.5-flash",
            )
            db.add(other_job_sess)
            db.commit()
            other_job_sess_id = other_job_sess.id

        wrong_job_patch = client.patch(
            f"/api/v1/jobs/{job_id}/status",
            json={"triage_status": "applied", "applied_tailor_session_id": other_job_sess_id},
        )
        assert wrong_job_patch.status_code == 422

        apply_res = client.patch(
            f"/api/v1/jobs/{job_id}/status",
            json={"triage_status": "applied", "applied_tailor_session_id": session_id},
        )
        assert apply_res.status_code == 200
        applied_job = apply_res.json()
        assert applied_job["triage_status"] == "applied"
        assert applied_job["applied_tailor_session_id"] == session_id
        assert applied_job["tailored_resume_count"] == 1

        list_res = client.get("/api/v1/jobs?triage_status=applied")
        assert list_res.status_code == 200
        assert list_res.json()["items"][0]["tailored_resume_count"] == 1
        assert list_res.json()["items"][0]["applied_tailor_session_id"] == session_id


def test_yaml_import_persists_local_header_and_resolves_without_env_and_zero_llm_pii(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Remove env-based candidate header overrides to verify local YAML header resolution
    monkeypatch.delenv("OUTWALL_RESUME_CANDIDATE_NAME", raising=False)
    monkeypatch.delenv("OUTWALL_RESUME_CANDIDATE_EMAIL", raising=False)
    get_settings.cache_clear()

    captured_llm_bodies: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode("utf-8")
        captured_llm_bodies.append(body)
        if "Identify up to 8 high-impact" in body:
            payload = {"gaps": []}
        else:
            payload = {
                "headline": "Senior Systems Engineer",
                "summary": "Experienced C++ and DPDK systems engineer.",
                "skill_groups": [{"category": "Systems", "items": ["C++", "DPDK"]}],
                "experience_sections": [
                    {
                        "organization": "CoreNet Labs",
                        "role": "Senior Systems Engineer",
                        "location": "Vancouver, BC",
                        "period": "Jan 2022 - Dec 2025",
                        "bullets": ["Built C++ DPDK packet processors."],
                    }
                ],
                "education_lines": ["Invented B.Sc."],
                "matched_keywords": ["C++", "DPDK"],
                "gap_talking_points": [],
            }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    db_url = f"sqlite+pysqlite:///{tmp_path / 'tailor_yaml_header.db'}"
    app = create_app(
        database_url=db_url,
        llm_http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep_fn=lambda _s: None,
    )

    yaml_text = """
contact:
  name: "Jordan Vance"
  location: "Vancouver, BC"
  phone: "+1-555-010-7777"
  email: "jordan.vance.private@example.org"
  linkedin: "linkedin.com/in/jordan-vance-sample"
  work_authorization_long: "Canadian citizen"
skills:
  Systems: ["C++", "DPDK"]
experience:
  - company: "CoreNet Labs"
    title_systems: "Senior Systems Engineer"
    location: "Vancouver, BC"
    dates: "Jan 2022 - Dec 2025"
    bullets:
      - "Built C++ DPDK packet processors."
education:
  - degree: "M.A.Sc. Computer Engineering"
    institution: "Pacific Institute of Technology"
    location: "Vancouver, BC"
    dates: "2018 - 2020"
publications:
  - citation: "Vance, J. 'Packet Pacing.' NetSys, 2020."
"""

    with TestClient(app) as client:
        job_id, _empty_id = _seed_jobs(app)

        import_res = client.post("/api/v1/dossier/import-yaml", json={"yaml_content": yaml_text})
        assert import_res.status_code == 200
        dossier_json = import_res.json()
        dossier_dump = json.dumps(dossier_json)
        assert "jordan.vance.private@example.org" not in dossier_dump
        assert "+1-555-010-7777" not in dossier_dump
        assert "Jordan Vance" not in dossier_dump
        assert len(dossier_json["education"]) == 1
        assert len(dossier_json["publications"]) == 1

        header_file = tmp_path / "resumes" / "local-default_header.json"
        assert header_file.is_file()

        create_res = client.post(f"/api/v1/jobs/{job_id}/tailor/sessions", json={})
        assert create_res.status_code == 201
        sess = create_res.json()
        assert sess["status"] == "completed"
        assert sess["pdf_filename"] == "Jordan_Vance_Resume.pdf"
        assert (
            sess["tailored_content"]["education"][0]["institution"]
            == "Pacific Institute of Technology"
        )
        assert sess["tailored_content"]["publications"] == [
            "Vance, J. 'Packet Pacing.' NetSys, 2020."
        ]

        # Ensure PDF contains the local-only header and zero PII reached the LLM
        dl_pdf = client.get(f"/api/v1/tailor/sessions/{sess['id']}/pdf?download=true")
        assert dl_pdf.status_code == 200
        pdf_file = tmp_path / "jordan_out.pdf"
        pdf_file.write_bytes(dl_pdf.content)
        extracted = PdfReader(str(pdf_file)).pages[0].extract_text() or ""
        assert "Jordan Vance" in extracted
        assert "jordan.vance.private@example.org" in extracted
        assert "Pacific Institute of Technology" in extracted

        joined_llm = "\n".join(captured_llm_bodies)
        assert "jordan.vance.private@example.org" not in joined_llm
        assert "+1-555-010-7777" not in joined_llm
        assert "Jordan Vance" not in joined_llm
