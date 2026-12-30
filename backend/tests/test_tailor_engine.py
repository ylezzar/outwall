"""Offline unit and guardrail tests for the Slice 4 resume tailoring engine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from outwall.config import Settings, get_settings
from outwall.models import Job
from outwall.schemas import (
    CandidateHeaderInput,
    DossierUpsertRequest,
    EducationEntry,
    ExperienceHighlight,
    NonExperienceGuardrail,
    RoleArchetype,
    SkillCategory,
    TailorGapAnswerInput,
    TailorSessionConfirmRequest,
    TailorSessionCreateRequest,
    WorkAuthorization,
)
from outwall.seed import seed_defaults
from outwall.services.dossier import get_dossier, upsert_dossier
from outwall.tailoring.guardrails import enforce_tailored_guardrails
from outwall.tailoring.llm import TailoredResumePayload
from outwall.tailoring.service import confirm_tailor_session, create_tailor_session


@pytest.fixture(autouse=True)
def _clear_settings_cache(monkeypatch: pytest.MonkeyPatch) -> None:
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
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _seed_job_and_dossier(db: Session) -> tuple[Job, str]:
    seed_defaults(db)
    job = Job(
        company_id="cloudflare",
        external_id="tailor-1",
        title="Staff Packet & Telemetry Systems Engineer",
        location_raw="San Francisco, CA",
        locations_json=["San Francisco, CA"],
        url="https://boards.greenhouse.io/cloudflare/jobs/tailor-1",
        description_text=(
            "Build high-throughput C++, DPDK, and TCP/IP packet pipelines. "
            "Required: Wireshark diagnostics, eBPF tracing, gRPC, BGP routing, "
            "Kubernetes orchestration, Terraform, and FPGA RTL prototyping."
        ),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    upsert_dossier(
        db,
        "local-default",
        DossierUpsertRequest(
            headline="Staff Systems & Networking Engineer",
            summary="9 years building Linux kernel and DPDK packet pipelines.",
            work_authorization=WorkAuthorization(
                canadian_citizen=True,
                canada_work_authorized=True,
                us_work_authorized=True,
            ),
            role_archetypes=[RoleArchetype(name="Systems & Networking", priority=10)],
            skills=[SkillCategory(category="Systems", items=["C++", "DPDK", "TCP/IP"])],
            verified_skills=["C++", "DPDK", "TCP/IP"],
            experience_highlights=[
                ExperienceHighlight(
                    organization="CoreNet Labs",
                    role="Senior Systems Engineer",
                    period="2020 - Present",
                    highlights=[
                        "Reduced tail latency by 42% across 10Gbps DPDK forwarding nodes.",
                        "Built Linux packet capture tooling in C++.",
                    ],
                    technologies=["C++", "DPDK", "Linux"],
                )
            ],
            non_experience_guardrails=[
                NonExperienceGuardrail(
                    skill="FPGA RTL",
                    keywords=["FPGA RTL", "FPGA"],
                    reason="No hardware RTL synthesis background",
                    do_not_claim=True,
                    do_not_ask_again=True,
                )
            ],
        ),
    )
    return job, "local-default"


def test_gap_suppression_max_five_cap_and_zero_pii_in_llm_prompt(
    db_session: Session,
    tmp_path: Path,
) -> None:
    job, user_id = _seed_job_and_dossier(db_session)
    captured_bodies: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_bodies.append(request.content.decode("utf-8"))
        # Return 8 candidate gaps: DPDK + TCP/IP (already in Dossier),
        # FPGA RTL (non_experience guardrail), plus 6 unknown skills -> cap at 5.
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "gaps": [
                                                {
                                                    "skill": "DPDK",
                                                    "importance": "high",
                                                    "jd_context": "DPDK packet pipelines",
                                                    "question": "Have you used DPDK?",
                                                },
                                                {
                                                    "skill": "TCP/IP",
                                                    "importance": "high",
                                                    "jd_context": "TCP/IP stacks",
                                                    "question": "Have you built TCP/IP stacks?",
                                                },
                                                {
                                                    "skill": "FPGA RTL",
                                                    "importance": "high",
                                                    "jd_context": "FPGA RTL prototyping",
                                                    "question": "Do you know FPGA RTL?",
                                                },
                                                {
                                                    "skill": "Wireshark",
                                                    "importance": "high",
                                                    "jd_context": "Wireshark diagnostics",
                                                    "question": "Have you used Wireshark?",
                                                },
                                                {
                                                    "skill": "eBPF",
                                                    "importance": "high",
                                                    "jd_context": "eBPF tracing",
                                                    "question": "Have you written eBPF programs?",
                                                },
                                                {
                                                    "skill": "gRPC",
                                                    "importance": "medium",
                                                    "jd_context": "gRPC services",
                                                    "question": "Have you built gRPC APIs?",
                                                },
                                                {
                                                    "skill": "BGP",
                                                    "importance": "medium",
                                                    "jd_context": "BGP routing",
                                                    "question": "Have you operated BGP?",
                                                },
                                                {
                                                    "skill": "Kubernetes",
                                                    "importance": "medium",
                                                    "jd_context": "Kubernetes orchestration",
                                                    "question": "Have you run Kubernetes?",
                                                },
                                                {
                                                    "skill": "Terraform",
                                                    "importance": "low",
                                                    "jd_context": "Terraform IaC",
                                                    "question": "Have you used Terraform?",
                                                },
                                            ]
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    settings = Settings(
        gemini_api_key="test-gemini-key",
        tailor_provider="gemini",
        tailor_output_dir=tmp_path / "resumes",
        resume_candidate_name="Secret Candidate Name",
        resume_candidate_email="secret.pii@example.com",
        resume_candidate_phone="+1-555-0199",
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    session = create_tailor_session(
        db_session,
        user_id=user_id,
        job_id=job.id,
        payload=TailorSessionCreateRequest(
            candidate_header=CandidateHeaderInput(
                full_name="Secret Override",
                email="override.pii@example.com",
            )
        ),
        settings=settings,
        http_client=client,
        sleep_fn=lambda _s: None,
    )

    assert session.status == "awaiting_gap_answers"
    skills = [q["skill"] for q in session.gap_questions_json]
    assert skills == ["Wireshark", "eBPF", "gRPC", "BGP", "Kubernetes"]
    assert len(skills) == 5

    # Local-only candidate contact PII must never be sent to external LLM providers.
    assert len(captured_bodies) == 1
    assert "secret.pii@example.com" not in captured_bodies[0]
    assert "override.pii@example.com" not in captured_bodies[0]
    assert "+1-555-0199" not in captured_bodies[0]
    assert "Secret Candidate Name" not in captured_bodies[0]


def test_confirm_dossier_learning_guardrails_and_zero_gap_auto_complete(
    db_session: Session,
    tmp_path: Path,
) -> None:
    job1, user_id = _seed_job_and_dossier(db_session)
    job2 = Job(
        company_id="cloudflare",
        external_id="tailor-2",
        title="Cloud Packet Control Plane Engineer",
        location_raw="San Francisco, CA",
        locations_json=["San Francisco, CA"],
        url="https://boards.greenhouse.io/cloudflare/jobs/tailor-2",
        description_text="Requires C++, DPDK, Wireshark, and Kubernetes.",
    )
    db_session.add(job2)
    db_session.commit()
    db_session.refresh(job2)

    call_stage: dict[str, Any] = {"step": "extract_1"}

    def handler(request: httpx.Request) -> httpx.Response:
        step = call_stage["step"]
        if step == "extract_1":
            payload = {
                "gaps": [
                    {
                        "skill": "Wireshark",
                        "importance": "high",
                        "jd_context": "Wireshark diagnostics",
                        "question": "Have you used Wireshark?",
                    },
                    {
                        "skill": "eBPF",
                        "importance": "high",
                        "jd_context": "eBPF tracing",
                        "question": "Have you written eBPF programs?",
                    },
                    {
                        "skill": "Kubernetes",
                        "importance": "medium",
                        "jd_context": "Kubernetes orchestration",
                        "question": "Have you operated Kubernetes?",
                    },
                ]
            }
        elif step == "draft_1":
            # Intentionally simulate an LLM trying to leak a guardrail ('FPGA RTL'),
            # claim an 'adjacent' skill ('eBPF'), claim a 'none' skill ('Kubernetes'),
            # and fabricate '80%' metrics on metric-less confirmed skill ('Wireshark').
            payload = {
                "headline": "Staff Systems & Networking Engineer",
                "summary": (
                    "Built DPDK pipelines. Delivered 80% faster Wireshark triage. "
                    "Designed FPGA RTL blocks."
                ),
                "skill_groups": [
                    {"category": "Systems", "items": ["C++", "DPDK", "eBPF", "Kubernetes"]},
                ],
                "experience_sections": [
                    {
                        "organization": "CoreNet Labs",
                        "role": "Senior Systems Engineer",
                        "period": "2020 - Present",
                        "bullets": [
                            "Reduced tail latency by 42% across 10Gbps DPDK forwarding nodes.",
                            "Used Wireshark to cut debugging time by 80% across 500 nodes.",
                            "Operated Kubernetes clusters in production.",
                            "Authored eBPF kernel probes for packet tracing.",
                        ],
                    }
                ],
                "education_lines": ["B.Sc. Computer Engineering"],
                "matched_keywords": ["C++", "DPDK", "Wireshark"],
                "gap_talking_points": [],
            }
        elif step == "extract_2":
            # LLM returns Wireshark (now in Dossier) and Kubernetes (now non_experience)
            payload = {
                "gaps": [
                    {
                        "skill": "Wireshark",
                        "importance": "high",
                        "jd_context": "Wireshark",
                        "question": "Wireshark?",
                    },
                    {
                        "skill": "Kubernetes",
                        "importance": "medium",
                        "jd_context": "Kubernetes",
                        "question": "Kubernetes?",
                    },
                ]
            }
        else:
            payload = {
                "headline": "Cloud Packet Control Plane Engineer",
                "summary": "Experienced C++ and DPDK systems engineer with Wireshark diagnostics.",
                "skill_groups": [{"category": "Systems", "items": ["C++", "DPDK", "Wireshark"]}],
                "experience_sections": [
                    {
                        "organization": "CoreNet Labs",
                        "role": "Senior Systems Engineer",
                        "period": "2020 - Present",
                        "bullets": [
                            "Reduced tail latency by 42% across 10Gbps DPDK forwarding nodes."
                        ],
                    }
                ],
                "education_lines": [],
                "matched_keywords": ["C++", "DPDK", "Wireshark"],
                "gap_talking_points": [],
            }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    settings = Settings(
        gemini_api_key="test-gemini-key",
        tailor_provider="gemini",
        tailor_output_dir=tmp_path / "resumes",
        resume_candidate_name="Jane Doe",
        tailor_max_expansion_passes=0,
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))

    # 1. Create session 1 -> awaiting_gap_answers
    s1 = create_tailor_session(
        db_session,
        user_id=user_id,
        job_id=job1.id,
        payload=TailorSessionCreateRequest(),
        settings=settings,
        http_client=client,
        sleep_fn=lambda _s: None,
    )
    assert s1.status == "awaiting_gap_answers"

    # 2. Confirm answers: Wireshark (confirmed, empty context, save_to_dossier=True),
    # eBPF (adjacent, prep-only), Kubernetes (none, remember_non_experience=True)
    call_stage["step"] = "draft_1"
    s1 = confirm_tailor_session(
        db_session,
        user_id=user_id,
        session_id=s1.id,
        payload=TailorSessionConfirmRequest(
            answers=[
                TailorGapAnswerInput(
                    question_id="gap-1",
                    status="confirmed",
                    user_context="",
                    save_to_dossier=True,
                ),
                TailorGapAnswerInput(
                    question_id="gap-2",
                    status="adjacent",
                    user_context="Read BCC trace scripts in lab",
                ),
                TailorGapAnswerInput(
                    question_id="gap-3",
                    status="none",
                    remember_non_experience=True,
                ),
            ]
        ),
        settings=settings,
        http_client=client,
        sleep_fn=lambda _s: None,
    )
    assert s1.status == "completed"
    assert s1.page_count == 1
    assert s1.pdf_filename == "Jane_Doe_Resume.pdf"

    # Verify tailored content respects all truthfulness guardrails
    content_text = json.dumps(s1.tailored_content_json)
    assert "FPGA RTL" not in content_text
    assert "Kubernetes" not in content_text
    assert "eBPF" not in content_text
    assert "80%" not in content_text
    assert "500 nodes" not in content_text
    assert "Wireshark" in content_text
    assert "42%" in content_text  # Verified Dossier metric preserved

    # Adjacent item MUST appear in interview prep talking points
    tp_skills = [tp["skill"] for tp in s1.interview_prep_json["gap_talking_points"]]
    assert "eBPF" in tp_skills

    # Verify Dossier learned Wireshark + Kubernetes non-experience, and NOT eBPF
    dossier = get_dossier(db_session, user_id)
    assert dossier is not None
    assert "Wireshark" in dossier.verified_skills_json
    assert "eBPF" not in dossier.verified_skills_json
    assert any(
        g["skill"] == "Kubernetes" and g["do_not_ask_again"] and g["do_not_claim"]
        for g in dossier.non_experience_guardrails_json
    )

    # 3. Job 2 has Wireshark & Kubernetes -> both suppressed -> 0 gaps -> immediate completion!
    # Job 2: extract_2 returns Wireshark + Kubernetes, both get suppressed,
    # so the service immediately invokes resume drafting on the same transport.
    def handler_job2(request: httpx.Request) -> httpx.Response:
        body = request.content.decode("utf-8")
        if "Identify up to 8 high-impact" in body:
            call_stage["step"] = "extract_2"
        else:
            call_stage["step"] = "draft_2"
        return handler(request)

    client2 = httpx.Client(transport=httpx.MockTransport(handler_job2))
    s2 = create_tailor_session(
        db_session,
        user_id=user_id,
        job_id=job2.id,
        payload=TailorSessionCreateRequest(),
        settings=settings,
        http_client=client2,
        sleep_fn=lambda _s: None,
    )
    assert s2.status == "completed"
    assert s2.gap_questions_json == []
    assert s2.page_count == 1


def _assert_gemini_schema_valid(node: Any) -> None:
    if isinstance(node, dict):
        assert "additionalProperties" not in node
        if "type" in node:
            assert isinstance(node["type"], str)
        for val in node.values():
            _assert_gemini_schema_valid(val)
    elif isinstance(node, list):
        for item in node:
            _assert_gemini_schema_valid(item)


def test_gemini_draft_schema_uses_openapi_nullable_strings(
    db_session: Session,
    tmp_path: Path,
) -> None:
    job, user_id = _seed_job_and_dossier(db_session)
    draft_requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_text = body["contents"][0]["parts"][0]["text"]
        if "Identify up to 8 high-impact" in json.dumps(body):
            payload = {"gaps": []}
        else:
            draft_requests.append(body)
            payload = {
                "headline": "Staff Systems Engineer",
                "summary": "Experienced C++ and DPDK systems engineer.",
                "skill_groups": [{"category": "Systems", "items": ["C++", "DPDK"]}],
                "experience_sections": [
                    {
                        "organization": None,
                        "role": "Senior Systems Engineer",
                        "period": None,
                        "bullets": ["Built C++ packet pipelines."],
                    }
                ],
                "education_lines": [],
                "matched_keywords": ["C++", "DPDK"],
                "gap_talking_points": [],
            }
        assert user_text
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    settings = Settings(
        gemini_api_key="test-gemini-key",
        tailor_provider="gemini",
        tailor_output_dir=tmp_path / "resumes",
        resume_candidate_name="Jane Doe",
        tailor_max_expansion_passes=0,
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    session = create_tailor_session(
        db_session,
        user_id=user_id,
        job_id=job.id,
        payload=TailorSessionCreateRequest(),
        settings=settings,
        http_client=client,
        sleep_fn=lambda _s: None,
    )
    assert session.status == "completed"
    assert len(draft_requests) == 1
    schema = draft_requests[0]["generationConfig"]["responseSchema"]
    _assert_gemini_schema_valid(schema)
    exp_props = schema["properties"]["experience_sections"]["items"]["properties"]
    assert exp_props["organization"] == {"type": "string", "nullable": True}
    assert exp_props["location"] == {"type": "string", "nullable": True}
    assert exp_props["period"] == {"type": "string", "nullable": True}


def test_deterministic_dossier_grounding_blocks_hallucinated_education_org_and_dates() -> None:
    from outwall.schemas import TailoredExperienceSection, TailoredSkillGroup
    from outwall.scoring.base import ScoringDossierInput

    dossier = ScoringDossierInput(
        headline="Senior Packet Systems Engineer",
        summary="6+ years building DPDK and Linux packet forwarding.",
        experience_highlights=[
            ExperienceHighlight(
                organization="CoreNet Labs",
                role="Senior Packet Systems Engineer",
                location="Vancouver, BC",
                period="Jan 2022 - Dec 2025",
                title_variants={
                    "telecom": "Senior Packet Systems Engineer",
                    "systems": "Senior Kernel Platform Engineer",
                },
                highlights=["Built 40Gbps DPDK pipelines."],
                technologies=["C++", "DPDK"],
            )
        ],
        education=[
            EducationEntry(
                degree="M.A.Sc. Electrical and Computer Engineering",
                institution="Pacific Institute of Technology",
                location="Vancouver, BC",
                period="2017 - 2019",
                note="Thesis: Programmable Kernel Datapaths",
            )
        ],
        publications=["Rivera, A. 'NIC Pacing.' NetSys, 2019."],
    )

    llm_output = TailoredResumePayload(
        headline="Senior Packet Systems Engineer",
        summary="Experienced kernel systems engineer.",
        skill_groups=[TailoredSkillGroup(category="Core", items=["C++", "DPDK"])],
        experience_sections=[
            TailoredExperienceSection(
                organization="CoreNet Labs",
                role="Senior Kernel Platform Engineer",
                location=None,
                period="Jan 2022 - Present",  # LLM wrongly changed end date to Present!
                bullets=["Built 40Gbps DPDK pipelines."],
            ),
            TailoredExperienceSection(
                organization="Fabricated Cloud Inc",
                role="Principal Wizard",
                location="Nowhere",
                period="2020 - 2021",
                bullets=["Invented imaginary role."],
            ),
        ],
        education_lines=["Bachelor of Science in Computer Science (Invented)"],
        matched_keywords=["DPDK"],
        gap_talking_points=[],
    )

    guarded = enforce_tailored_guardrails(llm_output, dossier, [])
    assert len(guarded.experience_sections) == 1
    sec = guarded.experience_sections[0]
    assert sec.organization == "CoreNet Labs"
    assert sec.role == "Senior Kernel Platform Engineer"  # verified title_variant allowed
    assert sec.location == "Vancouver, BC"  # restored from Dossier
    assert sec.period == "Jan 2022 - Dec 2025"  # Present overwritten with verified Dossier end date
    assert guarded.education == dossier.education
    assert guarded.publications == dossier.publications
    assert guarded.education_lines == []


def test_confirmed_skill_merges_into_existing_group_without_extra_category() -> None:
    from outwall.schemas import TailoredSkillGroup, TailorGapAnswerRecord
    from outwall.scoring.base import ScoringDossierInput

    dossier = ScoringDossierInput(
        headline="Senior Linux Application Developer",
        summary="Experienced systems engineer building Linux services.",
        non_experience_guardrails=[
            NonExperienceGuardrail(
                skill="Rust",
                keywords=["Rust"],
                reason="No production Rust experience",
                require_mandatory_context=True,
                do_not_claim=True,
                do_not_ask_again=True,
            )
        ],
    )
    confirmed_go = TailorGapAnswerRecord(
        question_id="q-go",
        skill="Go programming language",
        status="confirmed",
    )

    # (a) "Go" already present in Languages & Systems -> unchanged, no extra group, no duplicate
    payload_with_go = TailoredResumePayload(
        headline="Senior Linux Application Developer",
        summary="Experienced systems engineer building Linux services.",
        skill_groups=[
            TailoredSkillGroup(
                category="Languages & Systems",
                items=["C/C++", "Python", "Go", "Bash"],
            ),
            TailoredSkillGroup(category="Tools", items=["GoogleTest"]),
        ],
        experience_sections=[],
        matched_keywords=["Go"],
        gap_talking_points=[],
    )
    guarded_with_go = enforce_tailored_guardrails(payload_with_go, dossier, [confirmed_go])
    assert guarded_with_go.skill_groups == payload_with_go.skill_groups
    assert all(g.category != "Confirmed Role Skills" for g in guarded_with_go.skill_groups)
    all_items_a = [item for g in guarded_with_go.skill_groups for item in g.items]
    assert all_items_a.count("Go") == 1

    # (b) "Go" absent (GoogleTest must not falsely match) -> "Go" appended to Languages & Systems
    payload_without_go = TailoredResumePayload(
        headline="Senior Linux Application Developer",
        summary="Experienced systems engineer building Linux services.",
        skill_groups=[
            TailoredSkillGroup(category="Languages & Systems", items=["C++", "Python"]),
            TailoredSkillGroup(category="Tools", items=["GoogleTest", "Git"]),
        ],
        experience_sections=[],
        matched_keywords=[],
        gap_talking_points=[],
    )
    guarded_without_go = enforce_tailored_guardrails(
        payload_without_go, dossier, [confirmed_go]
    )
    assert len(guarded_without_go.skill_groups) == 2
    assert all(g.category != "Confirmed Role Skills" for g in guarded_without_go.skill_groups)
    assert guarded_without_go.skill_groups[0].category == "Languages & Systems"
    assert guarded_without_go.skill_groups[0].items == ["C++", "Python", "Go"]
    assert guarded_without_go.skill_groups[1].items == ["GoogleTest", "Git"]

    # (c) Confirmed skill listed in do_not_claim -> must not be added
    confirmed_rust = TailorGapAnswerRecord(
        question_id="q-rust",
        skill="Rust programming language",
        status="confirmed",
    )
    guarded_forbidden = enforce_tailored_guardrails(
        payload_without_go, dossier, [confirmed_rust]
    )
    assert guarded_forbidden.skill_groups == payload_without_go.skill_groups


def _seed_rich_job_and_dossier(db: Session) -> tuple[Job, str]:
    from outwall.schemas import VerifiedFact

    seed_defaults(db)
    job = Job(
        company_id="cloudflare",
        external_id="tailor-expand-1",
        title="Senior Software Engineer - Linux Performance",
        location_raw="Toronto, ON",
        locations_json=["Toronto, ON"],
        url="https://boards.greenhouse.io/cloudflare/jobs/tailor-expand-1",
        description_text=(
            "Optimize high-throughput C/C++ Linux networking systems using perf, eBPF, "
            "DPDK, multithreading, lock-free queues, TCP/IP, UDP, and Wireshark."
        ),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    upsert_dossier(
        db,
        "local-default",
        DossierUpsertRequest(
            headline="Senior C++ Linux Performance Engineer",
            summary="6 years building carrier-grade multithreaded Linux networking systems.",
            work_authorization=WorkAuthorization(
                canadian_citizen=True,
                canada_work_authorized=True,
            ),
            role_archetypes=[RoleArchetype(name="Systems & Performance", priority=10)],
            skills=[
                SkillCategory(category="Languages", items=["C++", "Python", "Bash", "CMake"]),
                SkillCategory(
                    category="Dataplane",
                    items=["DPDK", "eBPF", "perf", "GDB", "Wireshark", "gRPC", "TCP/IP"],
                ),
            ],
            verified_skills=[
                "C++",
                "Python",
                "Bash",
                "CMake",
                "DPDK",
                "eBPF",
                "perf",
                "GDB",
                "Wireshark",
                "gRPC",
                "TCP/IP",
            ],
            experience_highlights=[
                ExperienceHighlight(
                    organization="CoreNet Labs",
                    role="Senior Software Developer",
                    location="Ottawa, ON",
                    period="Sep 2022 - Nov 2026",
                    highlights=[
                        "Saved 3 CPU cores via DPDK eventdev atomic scheduling and inline crypto.",
                        "Raised throughput by 50% (3 to 4.5 Gbps) with SO_REUSEPORT and eBPF.",
                        "Eliminated leaks and double frees across DPDK mbuf pools in CI.",
                        "Led a team of 10 engineers delivering 4 releases as product owner.",
                    ],
                    technologies=["C++", "DPDK", "eBPF", "perf", "gRPC"],
                )
            ],
            verified_facts=[
                VerifiedFact(
                    category="experience_fact",
                    statement=(
                        "Patched DPDK with 32-byte aligned mbuf dynamic fields for lock-free "
                        "per-allocation stack trace diagnostics."
                    ),
                    tags=["DPDK", "lock-free"],
                )
            ],
            non_experience_guardrails=[
                NonExperienceGuardrail(
                    skill="Rust",
                    keywords=["Rust"],
                    reason="No production Rust experience",
                    do_not_claim=True,
                    do_not_ask_again=True,
                )
            ],
        ),
    )
    return job, "local-default"


def test_underfilled_baseline_runs_single_expansion_pass_and_enforces_guardrails(
    db_session: Session,
    tmp_path: Path,
) -> None:
    from pypdf import PdfReader

    job, user_id = _seed_rich_job_and_dossier(db_session)
    call_log: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sys_text = body["systemInstruction"]["parts"][0]["text"]
        user_text = body["contents"][0]["parts"][0]["text"]
        if "Identify up to 8 high-impact" in sys_text:
            call_log.append(("extract", user_text))
            payload: dict[str, Any] = {
                "gaps": [
                    {
                        "skill": "IPv6",
                        "importance": "medium",
                        "jd_context": "IPv6 networking",
                        "question": "Have you used IPv6?",
                    },
                    {
                        "skill": "PCAP",
                        "importance": "medium",
                        "jd_context": "PCAP capture tooling",
                        "question": "Have you used PCAP?",
                    },
                ]
            }
        elif "unused whitespace" in sys_text:
            call_log.append(("expand", user_text))
            # Include both valid unused Dossier content AND forbidden/fabricated items
            # to prove guardrails sanitize expanded drafts before PDF compilation.
            payload = {
                "headline": "Senior C++ Linux Performance Engineer",
                "summary": (
                    "Senior C++ engineer building carrier-grade Linux networking systems. "
                    "Authored Rust kernel drivers."
                ),
                "skill_groups": [
                    {"category": "Languages", "items": ["C++", "Python", "Bash", "CMake", "Rust"]},
                    {
                        "category": "Dataplane & Diagnostics",
                        "items": ["DPDK", "eBPF", "perf", "GDB", "Wireshark", "gRPC", "IPv6"],
                    },
                ],
                "experience_sections": [
                    {
                        "organization": "CoreNet Labs",
                        "role": "Senior Software Developer",
                        "location": "Ottawa, ON",
                        "period": "Sep 2022 - Nov 2026",
                        "bullets": [
                            "Saved 3 CPU cores via DPDK eventdev atomic scheduling and "
                            "inline crypto.",
                            "Raised throughput by 50% (3 to 4.5 Gbps) with SO_REUSEPORT "
                            "and eBPF.",
                            "Eliminated leaks and double frees across DPDK mbuf pools in CI.",
                            "Patched DPDK with 32-byte aligned mbuf dynamic fields for "
                            "lock-free per-allocation stack trace diagnostics.",
                            "Led a team of 10 engineers delivering 4 releases as product owner.",
                            "Used PCAP to speed packet triage by 99% across 500 servers.",
                            "Migrated stack to Rust for lower memory overhead.",
                        ],
                    }
                ],
                "education_lines": [],
                "matched_keywords": ["C++", "DPDK", "eBPF", "perf", "Wireshark"],
                "gap_talking_points": [],
            }
        else:
            call_log.append(("draft", user_text))
            payload = {
                "headline": "Senior C++ Linux Performance Engineer",
                "summary": "C++ Linux systems engineer.",
                "skill_groups": [{"category": "Languages", "items": ["C++", "DPDK"]}],
                "experience_sections": [
                    {
                        "organization": "CoreNet Labs",
                        "role": "Senior Software Developer",
                        "location": "Ottawa, ON",
                        "period": "Sep 2022 - Nov 2026",
                        "bullets": [
                            "Saved 3 CPU cores via DPDK eventdev atomic scheduling and "
                            "inline crypto."
                        ],
                    }
                ],
                "education_lines": [],
                "matched_keywords": ["C++", "DPDK"],
                "gap_talking_points": [],
            }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    settings = Settings(
        gemini_api_key="test-gemini-key",
        tailor_provider="gemini",
        tailor_output_dir=tmp_path / "resumes",
        resume_candidate_name="Alex Rivera",
        resume_candidate_email="secret.pii@example.com",
        tailor_target_min_fill_ratio=0.90,
        tailor_max_expansion_passes=1,
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    s = create_tailor_session(
        db_session,
        user_id=user_id,
        job_id=job.id,
        payload=TailorSessionCreateRequest(),
        settings=settings,
        http_client=client,
        sleep_fn=lambda _s: None,
    )
    assert s.status == "awaiting_gap_answers"

    s = confirm_tailor_session(
        db_session,
        user_id=user_id,
        session_id=s.id,
        payload=TailorSessionConfirmRequest(
            answers=[
                TailorGapAnswerInput(question_id="gap-1", status="adjacent"),
                TailorGapAnswerInput(question_id="gap-2", status="confirmed", user_context=""),
            ]
        ),
        settings=settings,
        http_client=client,
        sleep_fn=lambda _s: None,
    )
    assert s.status == "completed"
    assert s.page_count == 1
    assert [kind for kind, _ in call_log] == ["extract", "draft", "expand"]

    expand_prompt = call_log[2][1]
    assert "Layout Fill Feedback" in expand_prompt
    assert "remaining_pt" in expand_prompt
    assert "Unused Verified Dossier Inventory" in expand_prompt
    assert "Wireshark" in expand_prompt
    assert "32-byte aligned" in expand_prompt
    assert "secret.pii@example.com" not in expand_prompt
    assert "Alex Rivera" not in expand_prompt

    content_dump = json.dumps(s.tailored_content_json)
    assert "Wireshark" in content_dump
    assert "32-byte aligned" in content_dump
    assert "product owner" in content_dump
    assert "Rust" not in content_dump
    assert "IPv6" not in content_dump
    assert "99%" not in content_dump
    assert "500 servers" not in content_dump

    pdf_text = PdfReader(str(s.pdf_path)).pages[0].extract_text() or ""
    assert "Wireshark" in pdf_text
    assert "32-byte aligned" in pdf_text
    assert "Rust" not in pdf_text
    assert "IPv6" not in pdf_text
    assert "99%" not in pdf_text


@pytest.mark.parametrize("failure_mode", ["llm_error", "non_improving", "bullet_drop_overflow"])
def test_expansion_failure_or_rejection_falls_back_to_baseline_one_page_pdf(
    db_session: Session,
    tmp_path: Path,
    failure_mode: str,
) -> None:
    from pypdf import PdfReader

    job, user_id = _seed_rich_job_and_dossier(db_session)
    call_kinds: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sys_text = body["systemInstruction"]["parts"][0]["text"]
        if "Identify up to 8 high-impact" in sys_text:
            call_kinds.append("extract")
            payload: dict[str, Any] = {"gaps": []}
        elif "unused whitespace" in sys_text:
            call_kinds.append("expand")
            if failure_mode == "llm_error":
                return httpx.Response(500, json={"error": {"message": "upstream failure"}})
            if failure_mode == "non_improving":
                payload = {
                    "headline": "Senior C++ Linux Performance Engineer",
                    "summary": "C++ Linux systems engineer.",
                    "skill_groups": [{"category": "Languages", "items": ["C++"]}],
                    "experience_sections": [
                        {
                            "organization": "CoreNet Labs",
                            "role": "Senior Software Developer",
                            "location": "Ottawa, ON",
                            "period": "Sep 2022 - Nov 2026",
                            "bullets": ["Baseline marker bullet."],
                        }
                    ],
                    "education_lines": [],
                    "matched_keywords": ["C++"],
                    "gap_talking_points": [],
                }
            else:
                huge_bullets = [
                    f"Expanded overflow bullet {i} describing extensive kernel-bypass "
                    "dataplane tuning, multi-core scheduling, telemetry, and packet inspection."
                    for i in range(1, 25)
                ]
                payload = {
                    "headline": "Senior C++ Linux Performance Engineer",
                    "summary": " ".join(["Expanded verbose summary text."] * 10),
                    "skill_groups": [
                        {"category": "Languages", "items": ["C++", "Python", "DPDK", "eBPF"]}
                    ],
                    "experience_sections": [
                        {
                            "organization": "CoreNet Labs",
                            "role": "Senior Software Developer",
                            "location": "Ottawa, ON",
                            "period": "Sep 2022 - Nov 2026",
                            "bullets": huge_bullets,
                        },
                        {
                            "organization": "CoreNet Labs",
                            "role": "Senior Software Developer",
                            "location": "Ottawa, ON",
                            "period": "Sep 2022 - Nov 2026",
                            "bullets": huge_bullets,
                        },
                    ],
                    "education_lines": [],
                    "matched_keywords": ["C++"],
                    "gap_talking_points": [],
                }
        else:
            call_kinds.append("draft")
            payload = {
                "headline": "Senior C++ Linux Performance Engineer",
                "summary": "C++ Linux systems engineer.",
                "skill_groups": [{"category": "Languages", "items": ["C++"]}],
                "experience_sections": [
                    {
                        "organization": "CoreNet Labs",
                        "role": "Senior Software Developer",
                        "location": "Ottawa, ON",
                        "period": "Sep 2022 - Nov 2026",
                        "bullets": ["Baseline marker bullet."],
                    }
                ],
                "education_lines": [],
                "matched_keywords": ["C++"],
                "gap_talking_points": [],
            }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    settings = Settings(
        gemini_api_key="test-gemini-key",
        tailor_provider="gemini",
        tailor_output_dir=tmp_path / "resumes",
        resume_candidate_name="Alex Rivera",
        tailor_target_min_fill_ratio=0.90,
        tailor_max_expansion_passes=1,
        scoring_max_retries=0,
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    s = create_tailor_session(
        db_session,
        user_id=user_id,
        job_id=job.id,
        payload=TailorSessionCreateRequest(),
        settings=settings,
        http_client=client,
        sleep_fn=lambda _s: None,
    )

    assert s.status == "completed"
    assert s.page_count == 1
    assert call_kinds == ["extract", "draft", "expand"]
    assert s.tailored_content_json["experience_sections"][0]["bullets"] == [
        "Baseline marker bullet."
    ]
    assert s.pdf_path is not None and Path(s.pdf_path).is_file()
    reader = PdfReader(str(s.pdf_path))
    assert len(reader.pages) == 1
    pdf_text = reader.pages[0].extract_text() or ""
    assert "Baseline marker bullet." in pdf_text
    assert "Expanded overflow bullet" not in pdf_text


def test_sparse_dossier_and_disabled_setting_skip_expansion_call(
    db_session: Session,
    tmp_path: Path,
) -> None:
    job, user_id = _seed_rich_job_and_dossier(db_session)
    call_kinds: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sys_text = body["systemInstruction"]["parts"][0]["text"]
        if "Identify up to 8 high-impact" in sys_text:
            call_kinds.append("extract")
            payload: dict[str, Any] = {"gaps": []}
        elif "unused whitespace" in sys_text:
            call_kinds.append("expand")
            payload = {}
        else:
            call_kinds.append("draft")
            payload = {
                "headline": "Senior C++ Linux Performance Engineer",
                "summary": "C++ Linux systems engineer.",
                "skill_groups": [
                    {
                        "category": "All Skills",
                        "items": [
                            "C++", "Python", "Bash", "CMake", "DPDK",
                            "eBPF", "perf", "GDB", "Wireshark", "gRPC", "TCP/IP",
                        ],
                    }
                ],
                "experience_sections": [
                    {
                        "organization": "CoreNet Labs",
                        "role": "Senior Software Developer",
                        "location": "Ottawa, ON",
                        "period": "Sep 2022 - Nov 2026",
                        "bullets": [
                            "Saved 3 CPU cores via DPDK eventdev atomic scheduling and "
                            "inline crypto.",
                            "Raised throughput by 50% (3 to 4.5 Gbps) with SO_REUSEPORT "
                            "and eBPF.",
                            "Eliminated leaks and double frees across DPDK mbuf pools in CI.",
                            "Led a team of 10 engineers delivering 4 releases as product owner.",
                            "Patched DPDK with 32-byte aligned mbuf dynamic fields for "
                            "lock-free per-allocation stack trace diagnostics.",
                        ],
                    }
                ],
                "education_lines": [],
                "matched_keywords": ["C++", "DPDK"],
                "gap_talking_points": [],
            }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    # (a) All Dossier material already used -> skip expansion even with default max_passes=1
    s1 = create_tailor_session(
        db_session,
        user_id=user_id,
        job_id=job.id,
        payload=TailorSessionCreateRequest(),
        settings=Settings(
            gemini_api_key="test-gemini-key",
            tailor_provider="gemini",
            tailor_output_dir=tmp_path / "resumes",
            resume_candidate_name="Alex Rivera",
            tailor_target_min_fill_ratio=0.99,
            tailor_max_expansion_passes=1,
        ),
        http_client=client,
        sleep_fn=lambda _s: None,
    )
    assert s1.status == "completed"
    assert call_kinds == ["extract", "draft"]

    # (b) Explicit tailor_max_expansion_passes=0 skips expansion even when Dossier has unused items
    call_kinds.clear()
    upsert_dossier(
        db_session,
        user_id,
        DossierUpsertRequest(
            headline="Systems Engineer",
            skills=[SkillCategory(category="Core", items=["C++", "Wireshark", "gRPC"])],
            verified_skills=["C++", "Wireshark", "gRPC"],
        ),
    )
    s2 = create_tailor_session(
        db_session,
        user_id=user_id,
        job_id=job.id,
        payload=TailorSessionCreateRequest(),
        settings=Settings(
            gemini_api_key="test-gemini-key",
            tailor_provider="gemini",
            tailor_output_dir=tmp_path / "resumes",
            resume_candidate_name="Alex Rivera",
            tailor_target_min_fill_ratio=0.99,
            tailor_max_expansion_passes=0,
        ),
        http_client=client,
        sleep_fn=lambda _s: None,
    )
    assert s2.status == "completed"
    assert call_kinds == ["extract", "draft"]
