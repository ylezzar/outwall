"""Offline tests for DB-backed async scoring queue, RPM pacing, cooldown, fallback, and leases."""

from __future__ import annotations

import json
import re
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.config import Settings, get_settings
from outwall.connectors import PoliteHttpClient
from outwall.database import Base, create_db_engine, create_session_factory
from outwall.main import create_app
from outwall.models import Dossier, Job, ScoringQueueItem, ScoringWorkerState, UserJobState
from outwall.seed import seed_defaults
from outwall.worker.leases import acquire_or_renew_lease
from outwall.worker.queue import enqueue_jobs, get_queue_status, recover_stale_queue_items
from outwall.worker.runner import ScoringWorker


def _seed_dossier_and_jobs(
    session: Session, count: int, *, pre_scores: list[int] | None = None
) -> list[str]:
    seed_defaults(session)
    if session.scalar(select(Dossier).where(Dossier.user_id == "local-default")) is None:
        session.add(
            Dossier(
                user_id="local-default",
                headline="Staff Systems Engineer",
                verified_skills_json=["C++", "Linux", "DPDK"],
                work_authorization_json={"us_work_authorized": True},
            )
        )
    job_ids: list[str] = []
    for idx in range(count):
        jid = f"qjob-{idx}"
        score = pre_scores[idx] if pre_scores else (50 + idx * 5)
        job = Job(
            id=jid,
            company_id="apple",
            external_id=f"ext-{idx}",
            title=f"Systems Engineer {idx}",
            location_raw="Cupertino, CA",
            locations_json=["Cupertino, CA"],
            url=f"https://jobs.apple.com/en-us/details/{idx}",
            description_text="Build Linux networking systems in C++.",
        )
        session.add(job)
        session.flush()
        session.add(
            UserJobState(
                user_id="local-default",
                job_id=jid,
                pre_score=score,
                salary_status="unlisted",
                triage_status="pending_flare",
            )
        )
        job_ids.append(jid)
    session.commit()
    return job_ids


def _gemini_ok_response(job_ids: list[str]) -> httpx.Response:
    payload = json.dumps(
        {
            "results": [
                {
                    "job_id": jid,
                    "score": 88,
                    "flare": "green",
                    "landing_odds": "High",
                    "best_archetype": "Systems",
                    "dealbreakers": [],
                    "why_fit": "Strong C++ and Linux kernel match.",
                    "main_gap": "None",
                    "resume_angle": "Highlight DPDK systems work.",
                }
                for jid in job_ids
            ]
        }
    )
    return httpx.Response(
        200,
        json={"candidates": [{"content": {"parts": [{"text": payload}]}}]},
    )


def _extract_job_ids_from_prompt(prompt: str) -> list[str]:
    return re.findall(r'"job_id"\s*:\s*"([^"]+)"', prompt)


def _extract_job_ids_from_gemini_body(request: httpx.Request) -> list[str]:
    body = json.loads(request.content.decode("utf-8"))
    prompt = body["contents"][0]["parts"][0]["text"]
    return _extract_job_ids_from_prompt(prompt)


def test_score_all_drains_backlog_in_pre_score_desc_order_and_respects_rpm(
    tmp_path: Path, monkeypatch: Any
) -> None:
    db_path = tmp_path / "queue_drain.db"
    db_url = f"sqlite+pysqlite:///{db_path}"
    monkeypatch.setenv("OUTWALL_SCORER_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("OUTWALL_SCORING_CHUNK_SIZE", "2")
    monkeypatch.setenv("OUTWALL_SCORING_RPM", "12")

    claimed_order: list[str] = []
    dispatch_times: list[datetime] = []
    now_box = [datetime(2026, 12, 16, 10, 0, 0, tzinfo=UTC)]

    def fake_clock() -> datetime:
        return now_box[0]

    def fake_sleep(seconds: float) -> None:
        now_box[0] = now_box[0] + timedelta(seconds=seconds)

    def handler(request: httpx.Request) -> httpx.Response:
        dispatch_times.append(now_box[0])
        jids = _extract_job_ids_from_gemini_body(request)
        claimed_order.extend(jids)
        return _gemini_ok_response(jids)

    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        _seed_dossier_and_jobs(session, 5, pre_scores=[10, 95, 40, 80, 60])

    with httpx.Client(transport=httpx.MockTransport(handler)) as llm_client:
        app = create_app(
            database_url=db_url,
            llm_http_client=llm_client,
            enable_background_workers=False,
        )
        with TestClient(app) as client:
            resp = client.post("/api/v1/scoring/score-all")
            assert resp.status_code == 202
            data = resp.json()
            assert data["status"] == "accepted"
            assert data["enqueued_count"] == 5
            assert data["total_pending_backlog"] == 5

            # Duplicate score-all is idempotent
            dup_resp = client.post("/api/v1/scoring/score-all")
            assert dup_resp.status_code == 202
            assert dup_resp.json()["enqueued_count"] == 0

            worker = ScoringWorker(
                session_factory=session_factory,
                settings=Settings(
                    database_url=db_url,
                    scorer_provider="gemini",
                    gemini_api_key="test-gemini-key",
                    scoring_chunk_size=2,
                    scoring_rpm=12,
                ),
                llm_http_client=llm_client,
                clock_fn=fake_clock,
                sleep_fn=fake_sleep,
            )
            while worker.run_once():
                pass

            queue_resp = client.get("/api/v1/scoring/queue")
            assert queue_resp.status_code == 200
            q_body = queue_resp.json()
            assert q_body["queued_count"] == 0
            assert q_body["in_flight_count"] == 0
            assert q_body["completed_count"] == 5
            assert q_body["pending_flare_backlog"] == 0
            assert q_body["completed_in_run"] == 5
            assert q_body["status"] == "idle"

    assert claimed_order == ["qjob-1", "qjob-3", "qjob-4", "qjob-2", "qjob-0"]
    assert len(dispatch_times) == 3
    assert (dispatch_times[1] - dispatch_times[0]).total_seconds() >= 5.0
    assert (dispatch_times[2] - dispatch_times[1]).total_seconds() >= 5.0
    engine.dispose()


def test_score_all_rejects_missing_dossier_or_manual_batch(
    tmp_path: Path, monkeypatch: Any
) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'reject.db'}"
    monkeypatch.setenv("OUTWALL_SCORER_PROVIDER", "manual_batch")
    app = create_app(database_url=db_url, enable_background_workers=False)
    with TestClient(app) as client:
        resp_no_dossier = client.post("/api/v1/scoring/score-all")
        assert resp_no_dossier.status_code == 400
        assert "Dossier" in resp_no_dossier.json()["detail"]

        client.put("/api/v1/dossier", json={"headline": "Systems Eng"})
        resp_manual = client.post("/api/v1/scoring/score-all")
        assert resp_manual.status_code == 400
        assert "manual_batch" in resp_manual.json()["detail"]


def test_expedition_auto_enqueues_only_when_automated_and_dossier_present(
    tmp_path: Path, monkeypatch: Any
) -> None:
    apple_search = {
        "res": {
            "searchResults": [
                {
                    "positionId": "200581001",
                    "postingTitle": "Senior Linux Systems Engineer",
                    "locations": [
                        {
                            "name": "Cupertino",
                            "stateProvince": "CA",
                            "countryName": "United States",
                        }
                    ],
                    "team": {"teamName": "Core OS"},
                    "jobSummary": "Build C++ Linux networking stack.",
                }
            ]
        }
    }
    apple_detail = {
        "res": {
            "positionId": "200581001",
            "postingTitle": "Senior Linux Systems Engineer",
            "locations": [
                {
                    "name": "Cupertino",
                    "stateProvince": "CA",
                    "countryName": "United States",
                }
            ],
            "jobSummary": "<p>Build C++ Linux networking stack.</p>",
            "keyQualifications": "<p>C++, Linux, eBPF, DPDK.</p>",
            "payAndBenefits": "<p>Base pay is $200,000 - $260,000.</p>",
        }
    }

    phase = {"step": 1}

    def ats_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/search":
            body = json.loads(request.content.decode("utf-8"))
            if body.get("page") != 1:
                return httpx.Response(200, json={"res": {"searchResults": []}})
            return httpx.Response(200, json=apple_search)
        if request.url.path == "/api/v1/jobDetails/200581001":
            return httpx.Response(200, json=apple_detail)
        if phase["step"] == 2 and request.url.path == "/api/v1/jobDetails/200581009":
            return httpx.Response(
                200,
                json={
                    "res": {
                        "positionId": "200581009",
                        "postingTitle": "Principal Kernel Engineer",
                        "locations": [
                            {
                                "name": "Cupertino",
                                "stateProvince": "CA",
                                "countryName": "United States",
                            }
                        ],
                        "jobSummary": "<p>Build C++ Linux kernel DPDK drivers.</p>",
                        "keyQualifications": "<p>C++, Linux, DPDK.</p>",
                    }
                },
            )
        return httpx.Response(404)

    db_url = f"sqlite+pysqlite:///{tmp_path / 'auto_enq.db'}"
    monkeypatch.setenv("OUTWALL_SCORER_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    polite = PoliteHttpClient(
        transport=httpx.MockTransport(ats_handler),
        min_interval_seconds=0.0,
    )
    try:
        app = create_app(
            database_url=db_url,
            http_client=polite,
            enable_background_workers=False,
        )
        with TestClient(app) as client:
            # Missing Dossier -> queued_for_scoring == 0
            exp1 = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["apple"], "max_batch": 10},
            )
            assert exp1.status_code == 201
            assert exp1.json()["queued_for_scoring"] == 0

            # Add Dossier + second unseen Apple job
            client.put("/api/v1/dossier", json={"headline": "Systems Engineer"})
            phase["step"] = 2
            apple_search["res"]["searchResults"].append(
                {
                    "positionId": "200581009",
                    "postingTitle": "Principal Kernel Engineer",
                    "locations": [
                        {
                            "name": "Cupertino",
                            "stateProvince": "CA",
                            "countryName": "United States",
                        }
                    ],
                    "team": {"teamName": "Core OS"},
                    "jobSummary": "Build C++ Linux kernel DPDK drivers.",
                }
            )
            exp2 = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["apple"], "max_batch": 10},
            )
            assert exp2.status_code == 201
            assert exp2.json()["new_unseen"] == 1
            assert exp2.json()["ready_for_flare"] == 2
            assert exp2.json()["queued_for_scoring"] == 2

            # Repeat expedition while both remain queued is idempotent
            exp3 = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["apple"], "max_batch": 10},
            )
            assert exp3.status_code == 201
            assert exp3.json()["queued_for_scoring"] == 0
    finally:
        polite.close()


def test_429_retry_after_enters_cooldown_and_recovers_automatically(tmp_path: Path) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'cooldown.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        jids = _seed_dossier_and_jobs(session, 2)
        enqueue_jobs(session, user_id="local-default", job_ids=jids)

    now_box = [datetime(2026, 12, 16, 12, 0, 0, tzinfo=UTC)]
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "45"},
                json={"error": {"message": "Rate limit exceeded (RPM)"}},
            )
        return _gemini_ok_response(_extract_job_ids_from_gemini_body(request))

    settings = Settings(
        database_url=db_url,
        scorer_provider="gemini",
        gemini_api_key="test-key",
        scoring_rpm=0,
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as llm_client:
        worker = ScoringWorker(
            session_factory=session_factory,
            settings=settings,
            llm_http_client=llm_client,
            clock_fn=lambda: now_box[0],
            sleep_fn=lambda _s: None,
        )
        assert worker.run_once() is True

        with session_factory() as session:
            q_status = get_queue_status(session, user_id="local-default", settings=settings)
            assert q_status.status == "cooling_down"
            assert q_status.queued_count == 2
            assert q_status.in_flight_count == 0
            assert q_status.cooldown_until == now_box[0] + timedelta(seconds=45)

        # Before cooldown expires, worker does not dispatch
        now_box[0] = now_box[0] + timedelta(seconds=20)
        assert worker.run_once() is False
        assert calls["n"] == 1

        # After cooldown expires, worker resumes and completes the chunk
        now_box[0] = now_box[0] + timedelta(seconds=30)
        assert worker.run_once() is True
        assert calls["n"] == 2

        with session_factory() as session:
            q_status = get_queue_status(session, user_id="local-default", settings=settings)
            assert q_status.status == "idle"
            assert q_status.completed_count == 2
            assert q_status.pending_flare_backlog == 0
    engine.dispose()


def test_quota_exhaustion_and_503_fallback_to_secondary_provider(tmp_path: Path) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'fallback.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        jids = _seed_dossier_and_jobs(session, 2)
        enqueue_jobs(session, user_id="local-default", job_ids=jids)

    now_box = [datetime(2026, 12, 16, 14, 0, 0, tzinfo=UTC)]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "generativelanguage.googleapis.com":
            return httpx.Response(
                429,
                json={
                    "error": {
                        "code": 429,
                        "message": "Resource exhausted",
                        "status": "RESOURCE_EXHAUSTED",
                    }
                },
            )
        if request.url.host == "api.openai.com":
            body = json.loads(request.content.decode("utf-8"))
            req_ids = _extract_job_ids_from_prompt(body["messages"][1]["content"])
            content = json.dumps(
                {
                    "results": [
                        {
                            "job_id": jid,
                            "score": 84,
                            "flare": "green",
                            "landing_odds": "High",
                            "best_archetype": "Systems",
                            "dealbreakers": [],
                            "why_fit": "OpenAI fallback fit",
                            "main_gap": "None",
                            "resume_angle": "Systems angle",
                        }
                        for jid in req_ids
                    ]
                }
            )
            return httpx.Response(
                200, json={"choices": [{"message": {"content": content}}]}
            )
        return httpx.Response(500)

    settings = Settings(
        database_url=db_url,
        scorer_provider="gemini",
        gemini_api_key="g-key",
        openai_api_key="o-key",
        scoring_fallback_chain="gemini:gemini-2.5-flash,openai:gpt-4o-mini",
        scoring_rpm=0,
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as llm_client:
        worker = ScoringWorker(
            session_factory=session_factory,
            settings=settings,
            llm_http_client=llm_client,
            clock_fn=lambda: now_box[0],
            sleep_fn=lambda _s: None,
        )
        # First pass hits Gemini RESOURCE_EXHAUSTED and switches to OpenAI
        assert worker.run_once() is True
        # Second pass immediately scores with OpenAI fallback
        assert worker.run_once() is True

    with session_factory() as session:
        states = list(session.scalars(select(UserJobState)).all())
        assert len(states) == 2
        assert all(s.triage_status == "scored" for s in states)
        assert all(s.scoring_provider == "openai" for s in states)
        assert all(s.scoring_model == "gpt-4o-mini" for s in states)
    engine.dispose()


def test_single_flight_lease_pause_resume_retry_and_stale_recovery(
    tmp_path: Path, monkeypatch: Any
) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'recovery.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    now = datetime(2026, 12, 16, 16, 0, 0, tzinfo=UTC)

    with session_factory() as session:
        jids = _seed_dossier_and_jobs(session, 2)
        enqueue_jobs(session, user_id="local-default", job_ids=jids, now=now)
        # Simulate crashed worker leaving item 0 in_flight past stale TTL
        item0 = session.scalar(select(ScoringQueueItem).where(ScoringQueueItem.job_id == jids[0]))
        assert item0 is not None
        item0.status = "in_flight"
        item0.locked_by = "dead-worker"
        item0.locked_at = now - timedelta(seconds=600)
        # Simulate item 1 permanently failed for retry-failed verification
        item1 = session.scalar(select(ScoringQueueItem).where(ScoringQueueItem.job_id == jids[1]))
        assert item1 is not None
        item1.status = "failed"
        item1.attempts = 3
        item1.last_error = "Transient error"
        session.commit()

        # Competing worker holding lease prevents Worker B
        assert acquire_or_renew_lease(
            session,
            lease_name="scoring_worker",
            owner_id="worker-a",
            ttl_seconds=120,
            now=now,
        )
        assert not acquire_or_renew_lease(
            session,
            lease_name="scoring_worker",
            owner_id="worker-b",
            ttl_seconds=120,
            now=now + timedelta(seconds=10),
        )

        recovered = recover_stale_queue_items(session, stale_ttl_seconds=300, now=now)
        assert recovered == 1
        session.refresh(item0)
        assert item0.status == "queued"

    monkeypatch.setenv("OUTWALL_SCORER_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("OUTWALL_SCORING_FALLBACK_CHAIN", "")
    get_settings.cache_clear()
    app = create_app(database_url=db_url, enable_background_workers=False)
    with TestClient(app) as client:
        paused_resp = client.post("/api/v1/scoring/queue/pause")
        assert paused_resp.status_code == 200
        assert paused_resp.json()["paused"] is True

        # Persisted paused survives fresh app restart
        app2 = create_app(database_url=db_url, enable_background_workers=False)
        with TestClient(app2) as client2:
            status_after_restart = client2.get("/api/v1/scoring/queue").json()
            assert status_after_restart["paused"] is True
            assert status_after_restart["status"] == "paused"

            retry_resp = client2.post("/api/v1/scoring/queue/retry-failed")
            assert retry_resp.status_code == 200
            assert retry_resp.json()["retried_count"] == 1
            assert retry_resp.json()["queue"]["queued_count"] == 2

            with session_factory() as check_session:
                retried_item = check_session.scalar(
                    select(ScoringQueueItem).where(ScoringQueueItem.job_id == jids[1])
                )
                assert retried_item is not None
                assert retried_item.attempts == 0

            resumed = client2.post("/api/v1/scoring/queue/resume", json={"reset_cooldown": True})
            assert resumed.status_code == 200
            assert resumed.json()["paused"] is False

    # Verify concurrent SQLite WAL read while worker thread writes
    with session_factory() as session:
        ws = session.get(ScoringWorkerState, "local-default")
        assert ws is not None
        assert ws.paused is False

    def wal_reader() -> None:
        with session_factory() as s:
            _ = s.scalars(select(ScoringQueueItem)).all()

    t = threading.Thread(target=wal_reader)
    t.start()
    t.join(timeout=2)
    engine.dispose()


def test_sustained_503_triggers_fallback_and_waits_when_all_targets_cool_down(
    tmp_path: Path,
) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'sustained_503.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        jids = _seed_dossier_and_jobs(session, 2)
        enqueue_jobs(session, user_id="local-default", job_ids=jids)

    now_box = [datetime(2026, 12, 16, 18, 0, 0, tzinfo=UTC)]
    mode = {"fail_openai": True}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "generativelanguage.googleapis.com":
            return httpx.Response(503, headers={"Retry-After": "30"})
        if request.url.host == "api.openai.com":
            if mode["fail_openai"]:
                return httpx.Response(503, headers={"Retry-After": "20"})
            body = json.loads(request.content.decode("utf-8"))
            req_ids = _extract_job_ids_from_prompt(body["messages"][1]["content"])
            content = json.dumps(
                {
                    "results": [
                        {
                            "job_id": jid,
                            "score": 82,
                            "flare": "green",
                            "landing_odds": "High",
                            "best_archetype": "Systems",
                            "dealbreakers": [],
                            "why_fit": "OpenAI recovered",
                            "main_gap": "None",
                            "resume_angle": "Systems",
                        }
                        for jid in req_ids
                    ]
                }
            )
            return httpx.Response(
                200, json={"choices": [{"message": {"content": content}}]}
            )
        return httpx.Response(500)

    settings = Settings(
        database_url=db_url,
        scorer_provider="gemini",
        gemini_api_key="g-key",
        openai_api_key="o-key",
        scoring_fallback_chain="gemini:gemini-2.5-flash,openai:gpt-4o-mini",
        scoring_fallback_failure_threshold=2,
        scoring_rpm=0,
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as llm_client:
        worker = ScoringWorker(
            session_factory=session_factory,
            settings=settings,
            llm_http_client=llm_client,
            clock_fn=lambda: now_box[0],
            sleep_fn=lambda _s: None,
        )
        # First 503 on Gemini -> short cooldown (30s)
        assert worker.run_once() is True
        now_box[0] = now_box[0] + timedelta(seconds=31)
        # Second 503 on Gemini reaches threshold=2 -> advances fallback to OpenAI
        assert worker.run_once() is True
        with session_factory() as session:
            q_status = get_queue_status(session, user_id="local-default", settings=settings)
            assert q_status.active_provider == "openai"

        # OpenAI hits 503 twice -> threshold reached and all targets are cooling down
        assert worker.run_once() is True
        now_box[0] = now_box[0] + timedelta(seconds=21)
        assert worker.run_once() is True
        with session_factory() as session:
            q_status = get_queue_status(session, user_id="local-default", settings=settings)
            assert q_status.status == "cooling_down"

        # After cooldown expires and OpenAI recovers, jobs finish cleanly
        mode["fail_openai"] = False
        now_box[0] = now_box[0] + timedelta(seconds=60)
        assert worker.run_once() is True
        with session_factory() as session:
            q_status = get_queue_status(session, user_id="local-default", settings=settings)
            assert q_status.status == "idle"
            assert q_status.completed_count == 2
    engine.dispose()


def test_partial_chunk_validation_error_salvages_scores_and_retries_omitted_solo(
    tmp_path: Path,
) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'partial_salvage.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        jids = _seed_dossier_and_jobs(session, 3)
        enqueue_jobs(session, user_id="local-default", job_ids=jids)

    seen_calls: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        req_ids = _extract_job_ids_from_prompt(body["contents"][0]["parts"][0]["text"])
        seen_calls.append(req_ids)
        # First call omits the last job_id in the 3-job chunk; second call scores the 1 omitted job
        returned_ids = req_ids[:-1] if len(seen_calls) == 1 else req_ids
        payload = json.dumps(
            {
                "results": [
                    {
                        "job_id": jid,
                        "score": 84,
                        "flare": "green",
                        "landing_odds": "High",
                        "best_archetype": "Systems",
                        "dealbreakers": [],
                        "why_fit": "Strong match",
                        "main_gap": "None",
                        "resume_angle": "Systems",
                    }
                    for jid in returned_ids
                ]
            }
        )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": payload}]}}]},
        )

    settings = Settings(
        database_url=db_url,
        scorer_provider="gemini",
        gemini_api_key="g-key",
        scoring_chunk_size=3,
        scoring_rpm=0,
    )
    now = datetime(2026, 12, 16, 19, 0, 0, tzinfo=UTC)
    with httpx.Client(transport=httpx.MockTransport(handler)) as llm_client:
        worker = ScoringWorker(
            session_factory=session_factory,
            settings=settings,
            llm_http_client=llm_client,
            clock_fn=lambda: now,
            sleep_fn=lambda _s: None,
        )
        assert worker.run_once(now=now) is True
        with session_factory() as session:
            q_status = get_queue_status(session, user_id="local-default", settings=settings)
            assert q_status.completed_count == 2
            assert q_status.queued_count == 1
            assert q_status.failed_count == 0
            omitted_item = session.scalar(
                select(ScoringQueueItem).where(ScoringQueueItem.status == "queued")
            )
            assert omitted_item is not None
            assert omitted_item.attempts == 1

        assert worker.run_once(now=now) is True
        with session_factory() as session:
            q_status = get_queue_status(session, user_id="local-default", settings=settings)
            assert q_status.status == "idle"
            assert q_status.completed_count == 3
            assert q_status.queued_count == 0
            assert q_status.failed_count == 0
            assert len(seen_calls) == 2
            assert len(seen_calls[1]) == 1

    engine.dispose()


def test_manual_expedition_enqueues_deferred_and_skips_failed_items(
    tmp_path: Path, monkeypatch: Any
) -> None:
    search_items = [
        {
            "positionId": "200590001",
            "postingTitle": "Senior Kernel Systems Engineer",
            "locations": [
                {
                    "name": "Cupertino",
                    "stateProvince": "CA",
                    "countryName": "United States",
                }
            ],
            "team": {"teamName": "Core OS"},
            "jobSummary": "Build C++ Linux networking stack.",
        },
        {
            "positionId": "200590002",
            "postingTitle": "Staff Platform Engineer",
            "locations": [
                {
                    "name": "Cupertino",
                    "stateProvince": "CA",
                    "countryName": "United States",
                }
            ],
            "team": {"teamName": "Core OS"},
            "jobSummary": "Build Linux kernel drivers in C++.",
        },
    ]
    detail_by_id = {
        "200590001": {
            "res": {
                "positionId": "200590001",
                "postingTitle": "Senior Kernel Systems Engineer",
                "locations": [
                    {
                        "name": "Cupertino",
                        "stateProvince": "CA",
                        "countryName": "United States",
                    }
                ],
                "jobSummary": "<p>Build C++ Linux networking stack.</p>",
                "keyQualifications": "<p>C++, Linux, eBPF, DPDK.</p>",
            }
        },
        "200590002": {
            "res": {
                "positionId": "200590002",
                "postingTitle": "Staff Platform Engineer",
                "locations": [
                    {
                        "name": "Cupertino",
                        "stateProvince": "CA",
                        "countryName": "United States",
                    }
                ],
                "jobSummary": "<p>Build Linux kernel drivers in C++.</p>",
                "keyQualifications": "<p>C++, Linux, DPDK.</p>",
            }
        },
    }
    phase = {"fail_second_detail": True}

    def ats_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/search":
            body = json.loads(request.content.decode("utf-8"))
            if body.get("page") != 1:
                return httpx.Response(200, json={"res": {"searchResults": []}})
            return httpx.Response(200, json={"res": {"searchResults": search_items}})
        for pid, payload in detail_by_id.items():
            if request.url.path == f"/api/v1/jobDetails/{pid}":
                if pid == "200590002" and phase["fail_second_detail"]:
                    return httpx.Response(500, json={"error": "temporary failure"})
                return httpx.Response(200, json=payload)
        return httpx.Response(404)

    db_url = f"sqlite+pysqlite:///{tmp_path / 'manual_deferred.db'}"
    monkeypatch.setenv("OUTWALL_SCORER_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("OUTWALL_SCORING_FALLBACK_CHAIN", "")
    get_settings.cache_clear()

    polite = PoliteHttpClient(
        transport=httpx.MockTransport(ats_handler),
        min_interval_seconds=0.0,
    )
    try:
        app = create_app(
            database_url=db_url,
            http_client=polite,
            enable_background_workers=False,
        )
        with TestClient(app) as client:
            client.put("/api/v1/dossier", json={"headline": "Systems Engineer"})

            # Run 1: job 200590001 succeeds and is queued; job 200590002 fails detail fetch
            exp1 = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["apple"], "max_batch": 10},
            )
            assert exp1.status_code == 201
            assert exp1.json()["new_unseen"] == 2
            assert exp1.json()["ready_for_flare"] == 1
            assert exp1.json()["queued_for_scoring"] == 1

            # Mark job 200590001 queue row as failed to verify manual expedition skips it
            session_factory = app.state.session_factory
            with session_factory() as session:
                failed_item = session.scalar(select(ScoringQueueItem))
                assert failed_item is not None
                failed_item.status = "failed"
                failed_item.attempts = 3
                failed_item.last_error = "Permanent validation failure"
                failed_job_id = failed_item.job_id
                session.commit()

            # Run 2: job 200590002 detail fetch succeeds; must auto-enqueue despite existing job
            phase["fail_second_detail"] = False
            exp2 = client.post(
                "/api/v1/expeditions",
                json={"company_ids": ["apple"], "max_batch": 10},
            )
            assert exp2.status_code == 201
            assert exp2.json()["new_unseen"] == 0
            assert exp2.json()["ready_for_flare"] == 2
            assert exp2.json()["queued_for_scoring"] == 1

            with session_factory() as session:
                items = list(session.scalars(select(ScoringQueueItem)).all())
                by_job = {item.job_id: item for item in items}
                assert len(by_job) == 2
                assert by_job[failed_job_id].status == "failed"
                assert by_job[failed_job_id].attempts == 3
                other_items = [i for jid, i in by_job.items() if jid != failed_job_id]
                assert len(other_items) == 1
                assert other_items[0].status == "queued"
    finally:
        polite.close()


def test_enqueue_jobs_resets_attempts_on_failed_and_completed_items(
    tmp_path: Path, monkeypatch: Any
) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'reset_attempts.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    now = datetime(2026, 12, 16, 20, 0, 0, tzinfo=UTC)

    with session_factory() as session:
        jids = _seed_dossier_and_jobs(session, 2)
        enqueue_jobs(session, user_id="local-default", job_ids=jids, now=now)
        item0 = session.scalar(select(ScoringQueueItem).where(ScoringQueueItem.job_id == jids[0]))
        item1 = session.scalar(select(ScoringQueueItem).where(ScoringQueueItem.job_id == jids[1]))
        assert item0 is not None and item1 is not None
        item0.status = "failed"
        item0.attempts = 3
        item0.last_error = "Bad JSON"
        item1.status = "completed"
        item1.attempts = 2
        item1.last_error = "Old note"
        session.commit()

        # include_failed=False re-queues completed row (resetting attempts) but skips failed
        count_auto = enqueue_jobs(
            session,
            user_id="local-default",
            job_ids=jids,
            now=now,
            include_failed=False,
        )
        assert count_auto == 1
        session.refresh(item0)
        session.refresh(item1)
        assert item0.status == "failed"
        assert item0.attempts == 3
        assert item1.status == "queued"
        assert item1.attempts == 0
        assert item1.last_error is None
        assert item1.next_attempt_at is None

    monkeypatch.setenv("OUTWALL_SCORER_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("OUTWALL_SCORING_FALLBACK_CHAIN", "")
    get_settings.cache_clear()
    app = create_app(database_url=db_url, enable_background_workers=False)
    with TestClient(app) as client:
        resp = client.post("/api/v1/scoring/score-all")
        assert resp.status_code == 202
        assert resp.json()["enqueued_count"] == 1

    with session_factory() as session:
        item0_after = session.scalar(
            select(ScoringQueueItem).where(ScoringQueueItem.job_id == jids[0])
        )
        assert item0_after is not None
        assert item0_after.status == "queued"
        assert item0_after.attempts == 0
        assert item0_after.last_error is None
        assert item0_after.next_attempt_at is None
    engine.dispose()


def test_solo_chunk_validation_error_retries_with_backoff_and_caps_at_3(
    tmp_path: Path,
) -> None:
    # Case 1: Fails validation on attempts 1 and 2, succeeds on attempt 3
    db_url = f"sqlite+pysqlite:///{tmp_path / 'solo_retry_ok.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        jids = _seed_dossier_and_jobs(session, 1)
        enqueue_jobs(session, user_id="local-default", job_ids=jids)

    now_box = [datetime(2026, 12, 16, 21, 0, 0, tzinfo=UTC)]
    calls = {"n": 0}

    def retry_then_ok(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "not-json"}]}}]},
            )
        return _gemini_ok_response(_extract_job_ids_from_gemini_body(request))

    settings = Settings(
        database_url=db_url,
        scorer_provider="gemini",
        gemini_api_key="g-key",
        scoring_chunk_size=1,
        scoring_backoff_base_seconds=1.0,
        scoring_rpm=0,
    )
    with httpx.Client(transport=httpx.MockTransport(retry_then_ok)) as llm_client:
        worker = ScoringWorker(
            session_factory=session_factory,
            settings=settings,
            llm_http_client=llm_client,
            clock_fn=lambda: now_box[0],
            sleep_fn=lambda _s: None,
        )
        # Attempt 1 -> queued with 1s backoff
        assert worker.run_once(now=now_box[0]) is True
        with session_factory() as session:
            item = session.scalar(select(ScoringQueueItem))
            assert item is not None
            assert item.status == "queued"
            assert item.attempts == 1
            assert item.next_attempt_at is not None
            assert item.next_attempt_at.replace(tzinfo=UTC) == now_box[0] + timedelta(
                seconds=1
            )

        # Before backoff elapses -> skipped
        assert worker.run_once(now=now_box[0] + timedelta(milliseconds=500)) is False
        assert calls["n"] == 1

        # Attempt 2 -> queued with 2s backoff
        now_box[0] = now_box[0] + timedelta(seconds=1)
        assert worker.run_once(now=now_box[0]) is True
        with session_factory() as session:
            item = session.scalar(select(ScoringQueueItem))
            assert item is not None
            assert item.status == "queued"
            assert item.attempts == 2
            assert item.next_attempt_at is not None
            assert item.next_attempt_at.replace(tzinfo=UTC) == now_box[0] + timedelta(
                seconds=2
            )

        # Attempt 3 -> succeeds
        now_box[0] = now_box[0] + timedelta(seconds=2)
        assert worker.run_once(now=now_box[0]) is True
        with session_factory() as session:
            item = session.scalar(select(ScoringQueueItem))
            state = session.scalar(select(UserJobState))
            assert item is not None and item.status == "completed"
            assert item.attempts == 3
            assert state is not None and state.triage_status == "scored"
    engine.dispose()

    # Case 2: Fails validation on all 3 attempts -> permanently failed
    db_url_fail = f"sqlite+pysqlite:///{tmp_path / 'solo_retry_fail.db'}"
    engine_fail = create_db_engine(db_url_fail)
    Base.metadata.create_all(engine_fail)
    sf_fail = create_session_factory(engine_fail)
    with sf_fail() as session:
        jids_fail = _seed_dossier_and_jobs(session, 1)
        enqueue_jobs(session, user_id="local-default", job_ids=jids_fail)

    def always_bad(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "{bad"}]}}]},
        )

    t0 = datetime(2026, 12, 16, 22, 0, 0, tzinfo=UTC)
    settings_fail = Settings(
        database_url=db_url_fail,
        scorer_provider="gemini",
        gemini_api_key="g-key",
        scoring_chunk_size=1,
        scoring_backoff_base_seconds=1.0,
        scoring_rpm=0,
    )
    with httpx.Client(transport=httpx.MockTransport(always_bad)) as llm_client:
        worker_fail = ScoringWorker(
            session_factory=sf_fail,
            settings=settings_fail,
            llm_http_client=llm_client,
            clock_fn=lambda: t0,
            sleep_fn=lambda _s: None,
        )
        assert worker_fail.run_once(now=t0) is True
        assert worker_fail.run_once(now=t0 + timedelta(seconds=1)) is True
        assert worker_fail.run_once(now=t0 + timedelta(seconds=3)) is True

    with sf_fail() as session:
        item = session.scalar(select(ScoringQueueItem))
        ws = session.get(ScoringWorkerState, "local-default")
        assert item is not None
        assert item.status == "failed"
        assert item.attempts == 3
        assert item.next_attempt_at is None
        assert ws is not None and ws.failed_in_run == 1
    engine_fail.dispose()
