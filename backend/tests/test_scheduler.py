"""Offline tests for recurring schedule validation, DST, newly-unseen enqueue, and overlap."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from outwall.config import Settings
from outwall.connectors import PoliteHttpClient
from outwall.database import Base, create_db_engine, create_session_factory
from outwall.main import create_app
from outwall.models import Dossier, Expedition, Job, ScoringQueueItem, UserJobState, UserSchedule
from outwall.seed import seed_defaults
from outwall.services.schedule import compute_next_run_at
from outwall.worker.scheduler import ExpeditionScheduler


def test_schedule_api_validation_and_dst_next_run_at(tmp_path: Path) -> None:
    # Verify DST-aware next_run_at calculation (America/Toronto EST -> EDT)
    winter_utc = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)  # 07:00 EST
    next_winter = compute_next_run_at("0 8 * * *", "America/Toronto", after=winter_utc)
    assert next_winter == datetime(2026, 1, 15, 13, 0, 0, tzinfo=UTC)  # 08:00 EST (UTC-5)

    summer_utc = datetime(2026, 7, 15, 11, 0, 0, tzinfo=UTC)  # 07:00 EDT
    next_summer = compute_next_run_at("0 8 * * *", "America/Toronto", after=summer_utc)
    assert next_summer == datetime(2026, 7, 15, 12, 0, 0, tzinfo=UTC)  # 08:00 EDT (UTC-4)

    db_url = f"sqlite+pysqlite:///{tmp_path / 'sched_api.db'}"
    app = create_app(database_url=db_url, enable_background_workers=False)
    with TestClient(app) as client:
        get_resp = client.get("/api/v1/schedule")
        assert get_resp.status_code == 200
        assert get_resp.json()["enabled"] is False

        bad_cron = client.put(
            "/api/v1/schedule",
            json={
                "enabled": True,
                "cron_expression": "not-a-cron",
                "timezone": "America/Toronto",
                "max_batch": 25,
                "auto_score": True,
                "notify_enabled": True,
                "notify_min_flare": "green",
            },
        )
        assert bad_cron.status_code == 422

        bad_tz = client.put(
            "/api/v1/schedule",
            json={
                "enabled": True,
                "cron_expression": "0 8 * * *",
                "timezone": "Mars/Olympus",
                "max_batch": 25,
                "auto_score": True,
                "notify_enabled": True,
                "notify_min_flare": "green",
            },
        )
        assert bad_tz.status_code == 422

        ok_resp = client.put(
            "/api/v1/schedule",
            json={
                "enabled": True,
                "cron_expression": "0 8 * * *",
                "timezone": "America/Toronto",
                "company_ids": ["apple"],
                "max_batch": 25,
                "auto_score": True,
                "notify_enabled": True,
                "notify_min_flare": "green",
            },
        )
        assert ok_resp.status_code == 200
        body = ok_resp.json()
        assert body["enabled"] is True
        assert body["company_ids"] == ["apple"]
        assert body["next_run_at"] is not None
        assert body["next_run_at"].endswith(("Z", "+00:00"))
        assert body["updated_at"].endswith(("Z", "+00:00"))

        reloaded_resp = client.get("/api/v1/schedule")
        assert reloaded_resp.status_code == 200
        reloaded_body = reloaded_resp.json()
        assert reloaded_body["next_run_at"].endswith(("Z", "+00:00"))
        assert reloaded_body["updated_at"].endswith(("Z", "+00:00"))


def test_scheduler_enqueues_only_newly_unseen_jobs_and_preserves_existing(
    tmp_path: Path,
) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'sched_tick.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    with session_factory() as session:
        seed_defaults(session)
        session.add(Dossier(user_id="local-default", headline="Systems Engineer"))
        # Pre-existing backlog job (must NOT be auto-enqueued by scheduled run)
        pre_job = Job(
            id="pre-backlog-1",
            company_id="apple",
            external_id="200580000",
            title="Existing Backlog Role",
            location_raw="Cupertino, CA",
            locations_json=["Cupertino, CA"],
            url="https://jobs.apple.com/en-us/details/200580000",
        )
        # Pre-existing scored job (must remain scored)
        scored_job = Job(
            id="already-scored-1",
            company_id="apple",
            external_id="200580001",
            title="Already Scored Role",
            location_raw="Cupertino, CA",
            locations_json=["Cupertino, CA"],
            url="https://jobs.apple.com/en-us/details/200580001",
        )
        session.add_all([pre_job, scored_job])
        session.flush()
        session.add_all(
            [
                UserJobState(
                    user_id="local-default",
                    job_id="pre-backlog-1",
                    pre_score=70,
                    salary_status="unlisted",
                    triage_status="pending_flare",
                ),
                UserJobState(
                    user_id="local-default",
                    job_id="already-scored-1",
                    pre_score=85,
                    salary_status="unlisted",
                    triage_status="scored",
                    flare="green",
                    ai_score=91,
                ),
            ]
        )
        sched = session.scalar(
            select(UserSchedule).where(UserSchedule.user_id == "local-default")
        )
        assert sched is not None
        sched.enabled = True
        sched.company_ids_json = ["apple"]
        sched.next_run_at = datetime(2026, 12, 16, 13, 0, 0, tzinfo=UTC)
        session.commit()

    def ats_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/search":
            body = json.loads(request.content.decode("utf-8"))
            if body.get("page") != 1:
                return httpx.Response(200, json={"res": {"searchResults": []}})
            return httpx.Response(
                200,
                json={
                    "res": {
                        "searchResults": [
                            {
                                "positionId": "200580001",
                                "postingTitle": "Already Scored Role",
                                "locations": [
                                    {
                                        "name": "Cupertino",
                                        "stateProvince": "CA",
                                        "countryName": "United States",
                                    }
                                ],
                                "team": {"teamName": "Core OS"},
                                "jobSummary": "C++ Linux systems.",
                            },
                            {
                                "positionId": "200580999",
                                "postingTitle": "Brand New Kernel Role",
                                "locations": [
                                    {
                                        "name": "Cupertino",
                                        "stateProvince": "CA",
                                        "countryName": "United States",
                                    }
                                ],
                                "team": {"teamName": "Core OS"},
                                "jobSummary": "C++ Linux DPDK eBPF networking.",
                            },
                        ]
                    }
                },
            )
        if request.url.path == "/api/v1/jobDetails/200580999":
            return httpx.Response(
                200,
                json={
                    "res": {
                        "positionId": "200580999",
                        "postingTitle": "Brand New Kernel Role",
                        "locations": [
                            {
                                "name": "Cupertino",
                                "stateProvince": "CA",
                                "countryName": "United States",
                            }
                        ],
                        "jobSummary": "<p>Build C++ Linux DPDK eBPF networking.</p>",
                        "keyQualifications": "<p>C++, Linux, DPDK.</p>",
                    }
                },
            )
        return httpx.Response(404)

    settings = Settings(
        database_url=db_url,
        scorer_provider="gemini",
        gemini_api_key="test-key",
    )
    due_now = datetime(2026, 12, 16, 13, 1, 0, tzinfo=UTC)
    polite = PoliteHttpClient(
        transport=httpx.MockTransport(ats_handler),
        min_interval_seconds=0.0,
    )
    try:
        scheduler = ExpeditionScheduler(
            session_factory=session_factory,
            http_client=polite,
            settings=settings,
            clock_fn=lambda: due_now,
        )
        executed = scheduler.tick(now=due_now)
        assert executed == 1
    finally:
        polite.close()

    with session_factory() as session:
        exps = list(session.scalars(select(Expedition)).all())
        assert len(exps) == 1
        assert exps[0].trigger_source == "scheduled"
        assert exps[0].stats_json["queued_for_scoring"] == 1

        queued_items = list(session.scalars(select(ScoringQueueItem)).all())
        assert len(queued_items) == 1
        queued_job = session.get(Job, queued_items[0].job_id)
        assert queued_job is not None and queued_job.external_id == "200580999"

        scored_state = session.scalar(
            select(UserJobState).where(UserJobState.job_id == "already-scored-1")
        )
        assert scored_state is not None and scored_state.triage_status == "scored"
    engine.dispose()


def test_scheduler_overlap_protection_and_stale_lock_recovery(tmp_path: Path) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'sched_overlap.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    now = datetime(2026, 12, 16, 13, 0, 0, tzinfo=UTC)

    with session_factory() as session:
        seed_defaults(session)
        sched = session.scalar(
            select(UserSchedule).where(UserSchedule.user_id == "local-default")
        )
        assert sched is not None
        sched.enabled = True
        sched.next_run_at = now - timedelta(minutes=1)
        sched.running_lock_owner = "active-other-runner"
        sched.running_lock_acquired_at = now - timedelta(minutes=2)
        session.commit()

    def noop_handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("ATS should not be queried when overlap lock is active")

    settings = Settings(database_url=db_url, schedule_lock_ttl_seconds=1800)
    polite = PoliteHttpClient(
        transport=httpx.MockTransport(noop_handler),
        min_interval_seconds=0.0,
    )
    try:
        scheduler = ExpeditionScheduler(
            session_factory=session_factory,
            http_client=polite,
            settings=settings,
        )
        assert scheduler.tick(now=now) == 0

        with session_factory() as session:
            sched = session.scalar(
                select(UserSchedule).where(UserSchedule.user_id == "local-default")
            )
            assert sched is not None
            assert sched.last_status == "skipped_overlap"
            assert sched.next_run_at is not None
            assert sched.next_run_at.replace(tzinfo=UTC) > now

            # Simulate stale expired lock + orphaned running scheduled expedition
            sched.running_lock_owner = "crashed-runner"
            sched.running_lock_acquired_at = now - timedelta(hours=2)
            orphan = Expedition(
                triggered_by_user_id="local-default",
                started_at=now - timedelta(hours=2),
                status="running",
                trigger_source="scheduled",
                company_ids_json=["apple"],
                stats_json={},
            )
            session.add(orphan)
            session.commit()
            orphan_id = orphan.id

        recovered = scheduler.recover_stale_locks(now=now)
        assert recovered == 1

        with session_factory() as session:
            sched = session.scalar(
                select(UserSchedule).where(UserSchedule.user_id == "local-default")
            )
            orphan_after = session.get(Expedition, orphan_id)
            assert sched is not None and sched.running_lock_owner is None
            assert orphan_after is not None and orphan_after.status == "failed"
    finally:
        polite.close()
    engine.dispose()


def test_scheduler_preserves_mid_run_schedule_updates(
    tmp_path: Path, monkeypatch: object
) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'sched_midrun.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    now = datetime(2026, 12, 16, 13, 0, 0, tzinfo=UTC)  # 08:00 EST

    with session_factory() as session:
        seed_defaults(session)
        sched = session.scalar(
            select(UserSchedule).where(UserSchedule.user_id == "local-default")
        )
        assert sched is not None
        sched.enabled = True
        sched.cron_expression = "0 8 * * *"
        sched.timezone = "America/Toronto"
        sched.next_run_at = now - timedelta(minutes=1)
        session.commit()

    def fake_run_expedition(session, _http, *, user_id: str, **_kwargs: object) -> Expedition:
        # Simulate user editing cron to 10:00 AM EST (15:00 UTC) from another session mid-run
        with session_factory() as other_session:
            other_sched = other_session.scalar(
                select(UserSchedule).where(UserSchedule.user_id == user_id)
            )
            assert other_sched is not None
            other_sched.cron_expression = "0 10 * * *"
            other_session.commit()

        exp = Expedition(
            triggered_by_user_id=user_id,
            status="completed",
            trigger_source="scheduled",
            company_ids_json=["apple"],
            stats_json={"raw_fetched": 0, "ready_for_flare": 0},
        )
        session.add(exp)
        session.commit()
        session.refresh(exp)
        return exp

    monkeypatch.setattr("outwall.worker.scheduler.run_expedition", fake_run_expedition)

    settings = Settings(database_url=db_url)
    polite = PoliteHttpClient(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={})),
        min_interval_seconds=0.0,
    )
    try:
        scheduler = ExpeditionScheduler(
            session_factory=session_factory,
            http_client=polite,
            settings=settings,
        )
        assert scheduler.tick(now=now) == 1

        with session_factory() as session:
            sched = session.scalar(
                select(UserSchedule).where(UserSchedule.user_id == "local-default")
            )
            assert sched is not None
            assert sched.cron_expression == "0 10 * * *"
            # 10:00 EST on 2026-12-16 is 15:00 UTC (not 2026-12-17 13:00 UTC from old 8 AM cron)
            assert sched.next_run_at is not None
            assert sched.next_run_at.replace(tzinfo=UTC) == datetime(
                2026, 12, 16, 15, 0, 0, tzinfo=UTC
            )
    finally:
        polite.close()
    engine.dispose()


def test_scheduler_enqueues_deferred_job_resolving_to_pending_flare(
    tmp_path: Path,
) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'sched_deferred.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    now = datetime(2026, 12, 16, 13, 0, 0, tzinfo=UTC)

    with session_factory() as session:
        seed_defaults(session)
        session.add(Dossier(user_id="local-default", headline="Systems Engineer"))
        # Untouched pre-existing pending_flare backlog job (not returned by ATS search)
        pre_job = Job(
            id="pre-backlog-sched",
            company_id="apple",
            external_id="200570001",
            title="Existing Backlog Role",
            location_raw="Cupertino, CA",
            locations_json=["Cupertino, CA"],
            url="https://jobs.apple.com/en-us/details/200570001",
        )
        # Job whose catalog row already exists from Run 1 but landed in filtered_keywords
        deferred_job = Job(
            id="deferred-job-1",
            company_id="apple",
            external_id="200570002",
            title="Deferred Kernel Engineer",
            location_raw="Cupertino, CA",
            locations_json=["Cupertino, CA"],
            url="https://jobs.apple.com/en-us/details/200570002",
        )
        # Job with an existing failed queue row (must NOT be auto-requeued)
        failed_job = Job(
            id="failed-job-1",
            company_id="apple",
            external_id="200570003",
            title="Previously Failed Kernel Role",
            location_raw="Cupertino, CA",
            locations_json=["Cupertino, CA"],
            url="https://jobs.apple.com/en-us/details/200570003",
        )
        session.add_all([pre_job, deferred_job, failed_job])
        session.flush()
        session.add_all(
            [
                UserJobState(
                    user_id="local-default",
                    job_id="pre-backlog-sched",
                    pre_score=70,
                    salary_status="unlisted",
                    triage_status="pending_flare",
                ),
                UserJobState(
                    user_id="local-default",
                    job_id="deferred-job-1",
                    pre_score=0,
                    salary_status="unlisted",
                    triage_status="filtered_keywords",
                    filter_reason="pre_score_below_3",
                ),
                UserJobState(
                    user_id="local-default",
                    job_id="failed-job-1",
                    pre_score=0,
                    salary_status="unlisted",
                    triage_status="filtered_keywords",
                    filter_reason="pre_score_below_3",
                ),
                ScoringQueueItem(
                    user_id="local-default",
                    job_id="failed-job-1",
                    status="failed",
                    priority_score=50,
                    attempts=3,
                    last_error="Validation error",
                ),
            ]
        )
        sched = session.scalar(
            select(UserSchedule).where(UserSchedule.user_id == "local-default")
        )
        assert sched is not None
        sched.enabled = True
        sched.company_ids_json = ["apple"]
        sched.next_run_at = now
        session.commit()

    def ats_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/search":
            body = json.loads(request.content.decode("utf-8"))
            if body.get("page") != 1:
                return httpx.Response(200, json={"res": {"searchResults": []}})
            return httpx.Response(
                200,
                json={
                    "res": {
                        "searchResults": [
                            {
                                "positionId": "200570002",
                                "postingTitle": "Deferred Kernel Engineer",
                                "locations": [
                                    {
                                        "name": "Cupertino",
                                        "stateProvince": "CA",
                                        "countryName": "United States",
                                    }
                                ],
                                "team": {"teamName": "Core OS"},
                                "jobSummary": "C++ Linux DPDK eBPF networking.",
                            },
                            {
                                "positionId": "200570003",
                                "postingTitle": "Previously Failed Kernel Role",
                                "locations": [
                                    {
                                        "name": "Cupertino",
                                        "stateProvince": "CA",
                                        "countryName": "United States",
                                    }
                                ],
                                "team": {"teamName": "Core OS"},
                                "jobSummary": "C++ Linux DPDK eBPF networking.",
                            },
                        ]
                    }
                },
            )
        if request.url.path == "/api/v1/jobDetails/200570002":
            return httpx.Response(
                200,
                json={
                    "res": {
                        "positionId": "200570002",
                        "postingTitle": "Deferred Kernel Engineer",
                        "locations": [
                            {
                                "name": "Cupertino",
                                "stateProvince": "CA",
                                "countryName": "United States",
                            }
                        ],
                        "jobSummary": "<p>Build C++ Linux networking.</p>",
                        "keyQualifications": "<p>C++, Linux, DPDK, eBPF.</p>",
                    }
                },
            )
        if request.url.path == "/api/v1/jobDetails/200570003":
            return httpx.Response(
                200,
                json={
                    "res": {
                        "positionId": "200570003",
                        "postingTitle": "Previously Failed Kernel Role",
                        "locations": [
                            {
                                "name": "Cupertino",
                                "stateProvince": "CA",
                                "countryName": "United States",
                            }
                        ],
                        "jobSummary": "<p>Build C++ Linux networking.</p>",
                        "keyQualifications": "<p>C++, Linux, DPDK, eBPF.</p>",
                    }
                },
            )
        return httpx.Response(404)

    settings = Settings(
        database_url=db_url,
        scorer_provider="gemini",
        gemini_api_key="test-key",
    )
    polite = PoliteHttpClient(
        transport=httpx.MockTransport(ats_handler),
        min_interval_seconds=0.0,
    )
    try:
        scheduler = ExpeditionScheduler(
            session_factory=session_factory,
            http_client=polite,
            settings=settings,
        )
        assert scheduler.tick(now=now) == 1
    finally:
        polite.close()

    with session_factory() as session:
        exp = session.scalar(select(Expedition).order_by(Expedition.started_at.desc()))
        assert exp is not None
        assert exp.trigger_source == "scheduled"
        assert exp.stats_json["new_unseen"] == 0
        assert exp.stats_json["queued_for_scoring"] == 1

        items = list(session.scalars(select(ScoringQueueItem)).all())
        by_job = {i.job_id: i for i in items}
        assert "pre-backlog-sched" not in by_job
        assert by_job["deferred-job-1"].status == "queued"
        assert by_job["failed-job-1"].status == "failed"
        assert by_job["failed-job-1"].attempts == 3
    engine.dispose()
