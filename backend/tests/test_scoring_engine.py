"""Offline unit tests for pluggable LLM Flare scorers, retry/backoff, and chunking."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.config import Settings
from outwall.models import Company, Dossier, Expedition, Job, Territory, UserJobState
from outwall.scoring import (
    ScorerConfigError,
    ScorerValidationError,
    ScoringDossierInput,
    ScoringJobInput,
    get_scorer,
)
from outwall.scoring.base import ScorerTransientError
from outwall.scoring.providers import (
    configured_fallback_targets,
    parse_retry_after,
    resolve_fallback_chain,
)
from outwall.seed import seed_defaults
from outwall.services.scoring import score_expedition


def _sample_score_item(job_id: str, *, score: int = 86, flare: str = "green") -> dict[str, object]:
    odds = {"green": "High", "amber": "Stretch", "red": "Skip"}[flare]
    return {
        "job_id": job_id,
        "score": score,
        "flare": flare,
        "landing_odds": odds,
        "best_archetype": "Kernel & Data Plane",
        "dealbreakers": [],
        "why_fit": "Strong C++, DPDK, and Linux kernel fit.",
        "main_gap": "Limited production Rust.",
        "resume_angle": "Highlight 100Gbps packet processing.",
    }


def test_all_automated_providers_parse_mocked_structured_responses() -> None:
    jobs = [
        ScoringJobInput(
            job_id="job-1",
            company_id="apple",
            title="Kernel Network Engineer",
            location_raw="Cupertino, CA",
            description_text="C++ and DPDK systems role.",
        )
    ]
    dossier = ScoringDossierInput(
        headline="Staff Systems Engineer",
        verified_skills=["C++", "DPDK"],
    )
    payload_str = json.dumps({"results": [_sample_score_item("job-1")]})

    settings = Settings(
        gemini_api_key="test-gemini-key",
        openai_api_key="test-openai-key",
        anthropic_api_key="test-anthropic-key",
        ollama_base_url="http://ollama.local:11434",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "generativelanguage.googleapis.com":
            assert request.headers["x-goog-api-key"] == "test-gemini-key"
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": payload_str}]}}]},
            )
        if host == "api.openai.com":
            assert request.headers["authorization"] == "Bearer test-openai-key"
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": payload_str}}]},
            )
        if host == "api.anthropic.com":
            assert request.headers["x-api-key"] == "test-anthropic-key"
            return httpx.Response(
                200,
                json={
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "submit_flare_scores",
                            "input": {"results": [_sample_score_item("job-1")]},
                        }
                    ]
                },
            )
        if host == "ollama.local":
            return httpx.Response(200, json={"message": {"content": payload_str}})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        for provider_name in ("gemini", "openai", "anthropic", "ollama"):
            scorer = get_scorer(provider_name, settings, http_client=client)
            out = scorer.score_chunk(jobs, dossier)
            assert out["job-1"].score == 86
            assert out["job-1"].flare == "green"
            assert out["job-1"].landing_odds == "High"


def test_missing_api_key_and_unsupported_provider_errors() -> None:
    settings = Settings(gemini_api_key=None, openai_api_key=None, anthropic_api_key=None)

    with pytest.raises(ValueError, match="Unsupported scoring provider"):
        get_scorer("not_a_provider", settings)

    with pytest.raises(ScorerConfigError, match="GEMINI_API_KEY"):
        get_scorer("gemini", settings)

    with pytest.raises(ScorerConfigError, match="OPENAI_API_KEY"):
        get_scorer("openai", settings)

    with pytest.raises(ScorerConfigError, match="ANTHROPIC_API_KEY"):
        get_scorer("anthropic", settings)

    manual = get_scorer("manual_batch", settings)
    with pytest.raises(ScorerConfigError, match="POST /api/v1/jobs/scores"):
        manual.score_chunk([], ScoringDossierInput())


def test_invalid_llm_output_raises_validation_error() -> None:
    jobs = [
        ScoringJobInput(
            job_id="job-1",
            company_id="apple",
            title="Kernel Engineer",
            location_raw="Cupertino, CA",
        )
    ]
    bad_payload = json.dumps(
        {
            "results": [
                {
                    "job_id": "job-1",
                    "score": 150,  # out of range 0..100
                    "flare": "green",
                    "landing_odds": "High",
                    "best_archetype": "Kernel",
                    "dealbreakers": [],
                    "why_fit": "Fit",
                    "main_gap": "Gap",
                    "resume_angle": "Angle",
                }
            ]
        }
    )
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"message": {"content": bad_payload}})
    )
    settings = Settings(ollama_base_url="http://ollama.local:11434")
    with httpx.Client(transport=transport) as client:
        scorer = get_scorer("ollama", settings, http_client=client)
        with pytest.raises(ScorerValidationError):
            scorer.score_chunk(jobs, ScoringDossierInput())


def _seed_pending_jobs(db_session: Session, count: int) -> tuple[Expedition, list[Job]]:
    seed_defaults(db_session)
    db_session.add(
        Dossier(
            user_id="local-default",
            headline="Staff Systems Engineer",
            verified_skills_json=["C++", "DPDK"],
            work_authorization_json={"canadian_citizen": True, "us_citizen": False},
        )
    )
    territory = db_session.scalar(
        select(Territory).where(
            Territory.user_id == "local-default", Territory.slug == "bay_area"
        )
    )
    assert territory is not None
    company = db_session.get(Company, "apple")
    assert company is not None

    exp = Expedition(
        id="exp-chunk-test",
        triggered_by_user_id="local-default",
        status="completed",
        company_ids_json=["apple"],
        stats_json={},
    )
    db_session.add(exp)
    db_session.flush()

    jobs: list[Job] = []
    for idx in range(count):
        job = Job(
            id=f"job-{idx}",
            company_id="apple",
            external_id=f"ext-{idx}",
            title=f"Kernel Engineer {idx}",
            location_raw="Cupertino, CA",
            locations_json=["Cupertino, CA"],
            url=f"https://jobs.apple.com/{idx}",
            description_text="C++ and DPDK Linux kernel systems.",
        )
        db_session.add(job)
        db_session.flush()
        db_session.add(
            UserJobState(
                user_id="local-default",
                job_id=job.id,
                matched_territory_id=territory.id,
                matched_territories_json=["bay_area"],
                pre_score=50 - idx,
                salary_status="unlisted",
                triage_status="pending_flare",
                last_expedition_id=exp.id,
            )
        )
        jobs.append(job)

    db_session.commit()
    return exp, jobs


def test_chunked_scoring_retries_429_and_isolates_failed_chunk(db_session: Session) -> None:
    exp, _jobs = _seed_pending_jobs(db_session, 4)
    attempts: list[int] = [0]
    sleep_delays: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts[0] += 1
        body = json.loads(request.content.decode("utf-8"))
        user_msg = body["contents"][0]["parts"][0]["text"]

        # Chunk 1 contains job-0 and job-1: fail first attempt with 429, succeed on retry
        if '"job-0"' in user_msg:
            if attempts[0] == 1:
                return httpx.Response(429, json={"error": "rate limited"})
            chunk1_payload = json.dumps(
                {
                    "results": [
                        _sample_score_item("job-0", score=90, flare="green"),
                        _sample_score_item("job-1", score=72, flare="amber"),
                    ]
                }
            )
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": chunk1_payload}]}}]},
            )

        # Chunk 2 contains job-2 and job-3: fail permanently with 503
        return httpx.Response(503, json={"error": "upstream unavailable"})

    settings = Settings(
        gemini_api_key="test-key",
        scoring_chunk_size=2,
        scoring_max_retries=2,
        scoring_backoff_base_seconds=0.5,
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        summary = score_expedition(
            db_session,
            expedition_id=exp.id,
            user_id="local-default",
            settings=settings,
            provider="gemini",
            chunk_size=2,
            http_client=client,
            sleep_fn=sleep_delays.append,
        )

    assert summary.status == "partial"
    assert summary.attempted == 4
    assert summary.scored == 2
    assert summary.failed == 2
    assert summary.green == 1
    assert summary.amber == 1
    assert summary.chunks_processed == 1
    assert "chunk_2" in summary.errors
    # Chunk 1 slept once (0.5s); Chunk 2 slept twice (0.5s, 1.0s)
    assert sleep_delays == [0.5, 0.5, 1.0]

    # Verify chunk 1 persisted as scored while chunk 2 stayed pending_flare
    s0 = db_session.scalar(select(UserJobState).where(UserJobState.job_id == "job-0"))
    s2 = db_session.scalar(select(UserJobState).where(UserJobState.job_id == "job-2"))
    assert s0 is not None and s0.triage_status == "scored" and s0.flare == "green"
    assert s2 is not None and s2.triage_status == "pending_flare" and s2.flare is None
    assert "upstream unavailable" in summary.errors["chunk_2"]


def test_gemini_429_error_message_is_surfaced_without_leaking_key(db_session: Session) -> None:
    exp, _jobs = _seed_pending_jobs(db_session, 2)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={
                "error": {
                    "code": 429,
                    "message": "Resource has been exhausted (e.g. check quota).",
                    "status": "RESOURCE_EXHAUSTED",
                }
            },
        )

    settings = Settings(
        gemini_api_key="super-secret-gemini-key",
        scoring_chunk_size=2,
        scoring_max_retries=0,
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        summary = score_expedition(
            db_session,
            expedition_id=exp.id,
            user_id="local-default",
            settings=settings,
            provider="gemini",
            chunk_size=2,
            http_client=client,
            sleep_fn=lambda _s: None,
        )

    assert summary.status == "partial"
    assert summary.failed == 2
    err_msg = summary.errors["chunk_1"]
    assert "429" in err_msg
    assert "Resource has been exhausted" in err_msg
    assert "super-secret-gemini-key" not in err_msg


def test_consecutive_503_failures_abort_early_and_persist_errors(db_session: Session) -> None:
    exp, _jobs = _seed_pending_jobs(db_session, 6)
    call_count = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        return httpx.Response(
            503,
            json={"error": {"message": "This model is currently experiencing high demand."}},
        )

    settings = Settings(
        gemini_api_key="test-key",
        scoring_chunk_size=2,
        scoring_max_retries=0,
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        summary = score_expedition(
            db_session,
            expedition_id=exp.id,
            user_id="local-default",
            settings=settings,
            provider="gemini",
            chunk_size=2,
            http_client=client,
            sleep_fn=lambda _s: None,
        )

    assert call_count["n"] == 2
    assert summary.status == "partial"
    assert summary.scored == 0
    assert summary.failed == 6
    assert "chunk_1" in summary.errors
    assert "chunk_2" in summary.errors
    assert "aborted" in summary.errors
    assert "high demand" in summary.errors["chunk_1"]

    db_session.refresh(exp)
    persisted_scoring = (exp.stats_json or {}).get("scoring", {})
    assert persisted_scoring.get("errors", {}).get("aborted")
    remaining = db_session.scalars(
        select(UserJobState).where(UserJobState.triage_status == "pending_flare")
    ).all()
    assert len(remaining) == 6


def test_retry_after_parsing_and_quota_classification() -> None:
    ref = datetime(2026, 12, 16, 12, 0, 0, tzinfo=UTC)
    assert parse_retry_after("45", now=ref) == 45.0
    http_date = format_datetime(ref + timedelta(seconds=90), usegmt=True)
    parsed = parse_retry_after(http_date, now=ref)
    assert parsed is not None and 89.0 <= parsed <= 91.0
    assert parse_retry_after("invalid-date", now=ref) is None

    def quota_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"Retry-After": "30"},
            json={
                "error": {
                    "code": 429,
                    "message": "Resource has been exhausted (check quota).",
                    "status": "RESOURCE_EXHAUSTED",
                }
            },
        )

    settings = Settings(gemini_api_key="test-key")
    with httpx.Client(transport=httpx.MockTransport(quota_handler)) as client:
        scorer = get_scorer("gemini", settings, http_client=client)
        with pytest.raises(ScorerTransientError) as exc_info:
            scorer.score_chunk(
                [ScoringJobInput(job_id="j1", company_id="apple", title="Eng", location_raw="US")],
                ScoringDossierInput(),
            )
    assert exc_info.value.status_code == 429
    assert exc_info.value.retry_after_seconds == 30.0
    assert exc_info.value.is_quota_exhausted is True


def test_fallback_chain_resolution_skips_uncredentialed_targets() -> None:
    settings = Settings(
        scorer_provider="gemini",
        gemini_api_key="secret-gemini-key",
        openai_api_key=None,
        anthropic_api_key=None,
        scoring_fallback_chain=(
            "gemini:gemini-2.5-flash,openai:gpt-4o-mini,ollama:llama3.1:8b"
        ),
    )
    resolved = resolve_fallback_chain(settings)
    assert len(resolved) == 3
    assert resolved[0].provider == "gemini" and resolved[0].configured is True
    assert resolved[1].provider == "openai" and resolved[1].configured is False
    assert resolved[1].reason == "Missing OPENAI_API_KEY"
    assert resolved[2].provider == "ollama" and resolved[2].configured is True

    configured = configured_fallback_targets(settings)
    assert [(t.provider, t.model) for t in configured] == [
        ("gemini", "gemini-2.5-flash"),
        ("ollama", "llama3.1:8b"),
    ]
    serialized = json.dumps([asdict(t) for t in resolved])
    assert "secret-gemini-key" not in serialized


def test_scoring_prompt_includes_yoe_bounds_when_known() -> None:
    from outwall.schemas import EducationEntry
    from outwall.scoring.prompts import SYSTEM_PROMPT, build_scoring_user_prompt

    assert "effective_years_of_experience" in SYSTEM_PROMPT
    assert "yoe_green_max_years" in SYSTEM_PROMPT
    assert "yoe_amber_max_years" in SYSTEM_PROMPT

    jobs = [
        ScoringJobInput(
            job_id="j1",
            company_id="acme",
            title="Staff Engineer",
            location_raw="San Jose, CA",
            description_text="10+ years of software engineering experience.",
        )
    ]

    with_yoe = build_scoring_user_prompt(
        jobs,
        ScoringDossierInput(
            headline="Systems Engineer",
            effective_years_of_experience=6,
            yoe_green_max_overage=2,
            yoe_amber_max_overage=4,
            education=[EducationEntry(degree="M.A.Sc. ECE", institution="Tech U")],
        ),
    )
    assert '"effective_years_of_experience": 6' in with_yoe
    assert '"yoe_green_max_years": 8' in with_yoe
    assert '"yoe_amber_max_years": 10' in with_yoe
    assert '"M.A.Sc. ECE"' in with_yoe

    without_yoe = build_scoring_user_prompt(
        jobs,
        ScoringDossierInput(headline="Systems Engineer", effective_years_of_experience=None),
    )
    assert "effective_years_of_experience" not in without_yoe
    assert "yoe_green_max_years" not in without_yoe
    assert "yoe_amber_max_years" not in without_yoe


def test_score_expedition_applies_yoe_amber_cap_and_red_override(db_session: Session) -> None:
    expedition, jobs = _seed_pending_jobs(db_session, 3)
    dossier = db_session.scalar(select(Dossier).where(Dossier.user_id == "local-default"))
    assert dossier is not None
    dossier.years_of_experience = 5.75  # rounds half-up to 6
    dossier.yoe_green_max_overage = 2
    dossier.yoe_amber_max_overage = 4

    jobs[0].description_text = "Minimum Qualifications:\n- 8+ years of C++ experience."
    jobs[1].description_text = "Requirements:\n- 10+ years of software engineering experience."
    jobs[2].description_text = "Requirements:\n- 12+ years of distributed systems experience."
    db_session.commit()

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert "effective_years_of_experience" in json.dumps(body)
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "results": [
                                _sample_score_item(jobs[0].id, score=90, flare="green"),
                                _sample_score_item(jobs[1].id, score=89, flare="green"),
                                _sample_score_item(jobs[2].id, score=87, flare="green"),
                            ]
                        }
                    )
                }
            },
        )

    settings = Settings(
        ollama_base_url="http://ollama.local:11434",
        scoring_chunk_size=5,
        scoring_backoff_base_seconds=0.0,
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        res = score_expedition(
            db_session,
            expedition_id=expedition.id,
            user_id="local-default",
            settings=settings,
            provider="ollama",
            http_client=client,
        )

    assert res.status == "completed"
    assert res.green == 1
    assert res.amber == 1
    assert res.red == 1
    assert res.hard_rule_overrides == 2

    by_id = {item.job_id: item for item in res.results}
    assert by_id[jobs[0].id].flare == "green"
    assert by_id[jobs[0].id].score == 90

    assert by_id[jobs[1].id].flare == "amber"
    assert by_id[jobs[1].id].landing_odds == "Stretch"
    assert by_id[jobs[1].id].score <= 74
    assert by_id[jobs[1].id].hard_rule_triggered is True

    assert by_id[jobs[2].id].flare == "red"
    assert by_id[jobs[2].id].landing_odds == "Skip"
    assert by_id[jobs[2].id].score <= 35
    assert by_id[jobs[2].id].hard_rule_triggered is True
