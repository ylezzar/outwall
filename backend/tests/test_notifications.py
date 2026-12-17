"""Offline tests for webhook, ntfy, and SMTP digest notifications, thresholds, and dedup."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.config import Settings
from outwall.main import create_app
from outwall.models import Job, Territory, UserJobState, UserSchedule
from outwall.notifications.service import dispatch_digest_for_user
from outwall.seed import seed_defaults


class _FakeSmtp:
    def __init__(self, sent_messages: list[EmailMessage], *, fail: bool = False) -> None:
        self._sent = sent_messages
        self._fail = fail
        self.tls_started = False
        self.logged_in = False

    def __enter__(self) -> _FakeSmtp:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def starttls(self) -> None:
        self.tls_started = True

    def login(self, _user: str, _password: str) -> None:
        self.logged_in = True

    def send_message(self, msg: EmailMessage) -> None:
        if self._fail:
            raise RuntimeError("SMTP server unavailable")
        self._sent.append(msg)


def _seed_scored_jobs(session: Session) -> dict[str, UserJobState]:
    seed_defaults(session)
    toronto = session.scalar(
        select(Territory).where(
            Territory.user_id == "local-default", Territory.slug == "toronto_on"
        )
    )
    assert toronto is not None

    jobs_spec = [
        (
            "green-listed",
            "Principal Systems Eng",
            "green",
            92,
            "meets_floor",
            220000,
            250000,
            "CAD",
        ),
        ("green-unlisted", "Staff Kernel Eng", "green", 86, "unlisted", None, None, None),
        ("amber-1", "Senior Platform Eng", "amber", 74, "unlisted", None, None, None),
        ("red-1", "Junior Frontend Eng", "red", 25, "below_floor", 100000, 120000, "CAD"),
    ]
    states: dict[str, UserJobState] = {}
    for jid, title, flare, ai_score, sal_status, smin, smax, curr in jobs_spec:
        session.add(
            Job(
                id=jid,
                company_id="apple",
                external_id=f"ext-{jid}",
                title=title,
                location_raw="Toronto, ON",
                locations_json=["Toronto, ON"],
                url=f"https://jobs.apple.com/en-us/details/{jid}",
                salary_min=smin,
                salary_max=smax,
                salary_currency=curr,
            )
        )
        session.flush()
        state = UserJobState(
            user_id="local-default",
            job_id=jid,
            matched_territory_id=toronto.id,
            pre_score=80,
            salary_status=sal_status,
            triage_status="scored",
            flare=flare,
            ai_score=ai_score,
            landing_odds="High" if flare == "green" else "Stretch",
            why_fit=f"Fit note for {jid}",
        )
        session.add(state)
        states[jid] = state
    session.commit()
    return states


def test_digest_fires_only_for_unnotified_qualifying_flares_and_deduplicates(
    db_session: Session,
) -> None:
    _seed_scored_jobs(db_session)

    webhook_calls: list[dict[str, Any]] = []
    ntfy_calls: list[tuple[dict[str, str], str]] = []
    smtp_messages: list[EmailMessage] = []

    def http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "hooks.example.test":
            webhook_calls.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"ok": True})
        if request.url.host == "ntfy.example.test":
            ntfy_calls.append((dict(request.headers), request.content.decode("utf-8")))
            return httpx.Response(200, text="ok")
        return httpx.Response(404)

    settings = Settings(
        _env_file=None,
        public_url="https://outwall.local",
        notify_webhook_url="https://hooks.example.test/digest",
        notify_webhook_bearer_token="secret-webhook-token",
        notify_ntfy_url="https://ntfy.example.test/outwall",
        notify_ntfy_token="secret-ntfy-token",
        notify_smtp_host="smtp.example.test",
        notify_smtp_port=587,
        notify_smtp_username="bot@example.test",
        notify_smtp_password="secret-smtp-password",
        notify_smtp_from="bot@example.test",
        notify_smtp_to="user@example.test",
    )

    now = datetime(2026, 12, 16, 15, 0, 0, tzinfo=UTC)
    with httpx.Client(transport=httpx.MockTransport(http_handler)) as client:
        results = dispatch_digest_for_user(
            db_session,
            user_id="local-default",
            settings=settings,
            http_client=client,
            smtp_factory=lambda _h, _p: _FakeSmtp(smtp_messages),
            now=now,
        )
        assert len(results) == 3
        assert all(r.ok for r in results)

        assert len(webhook_calls) == 1
        assert webhook_calls[0]["count"] == 2
        titles = [j["title"] for j in webhook_calls[0]["jobs"]]
        assert titles == ["Principal Systems Eng", "Staff Kernel Eng"]
        unlisted_summary = webhook_calls[0]["jobs"][1]["salary_summary"]
        assert "Salary unlisted vs. floor CAD 155,000" in unlisted_summary
        listed_url = webhook_calls[0]["jobs"][0]["url"]
        assert listed_url == "https://jobs.apple.com/en-us/details/green-listed"

        assert len(ntfy_calls) == 1
        assert "Outwall Flare Digest: 2 new high-signal roles" in ntfy_calls[0][0]["title"]
        assert len(smtp_messages) == 1

        # Second pass immediately sends ZERO alerts (deduplicated by notified_at)
        second = dispatch_digest_for_user(
            db_session,
            user_id="local-default",
            settings=settings,
            http_client=client,
            smtp_factory=lambda _h, _p: _FakeSmtp(smtp_messages),
            now=now,
        )
        assert second == []
        assert len(webhook_calls) == 1

        # Amber-only threshold does NOT notify on Red, DOES notify on Amber when configured
        sched = db_session.scalar(
            select(UserSchedule).where(UserSchedule.user_id == "local-default")
        )
        assert sched is not None
        sched.notify_min_flare = "amber"
        db_session.commit()

        third = dispatch_digest_for_user(
            db_session,
            user_id="local-default",
            settings=settings,
            http_client=client,
            smtp_factory=lambda _h, _p: _FakeSmtp(smtp_messages),
            now=now,
        )
        assert len(third) == 3
        assert webhook_calls[1]["count"] == 1
        assert webhook_calls[1]["jobs"][0]["job_id"] == "amber-1"


def test_total_adapter_failure_leaves_notified_at_null_for_retry(
    db_session: Session,
) -> None:
    _seed_scored_jobs(db_session)

    def fail_http(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Down")

    settings = Settings(
        _env_file=None,
        notify_webhook_url="https://hooks.example.test/digest",
    )
    with httpx.Client(transport=httpx.MockTransport(fail_http)) as client:
        results = dispatch_digest_for_user(
            db_session,
            user_id="local-default",
            settings=settings,
            http_client=client,
        )
    assert len(results) == 1
    assert results[0].ok is False
    green = db_session.scalar(
        select(UserJobState).where(UserJobState.job_id == "green-listed")
    )
    assert green is not None and green.notified_at is None


def test_test_notification_endpoint_never_leaks_secrets_or_mutates_notified_at(
    tmp_path: Path, monkeypatch: Any
) -> None:
    db_url = f"sqlite+pysqlite:///{tmp_path / 'notif_api.db'}"
    monkeypatch.setenv("OUTWALL_NOTIFY_WEBHOOK_URL", "https://hooks.example.test/secret-hook")
    monkeypatch.setenv("OUTWALL_NOTIFY_WEBHOOK_BEARER_TOKEN", "top-secret-bearer")
    monkeypatch.setenv("OUTWALL_NOTIFY_NTFY_URL", "https://ntfy.example.test/secret-topic")

    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(handler)) as notif_client:
        app = create_app(
            database_url=db_url,
            enable_background_workers=False,
            notification_http_client=notif_client,
        )
        with TestClient(app) as client:
            with app.state.session_factory() as session:
                _seed_scored_jobs(session)

            sched_resp = client.get("/api/v1/schedule")
            assert sched_resp.status_code == 200
            sched_text = sched_resp.text
            assert "secret-hook" not in sched_text
            assert "top-secret-bearer" not in sched_text
            assert "secret-topic" not in sched_text
            assert sched_resp.json()["notification_channels"] == {
                "webhook_configured": True,
                "ntfy_configured": True,
                "email_configured": False,
            }

            test_resp = client.post("/api/v1/notifications/test")
            assert test_resp.status_code == 200
            body = test_resp.json()
            assert body["configured_count"] == 2
            assert body["sent_count"] == 2
            assert len(seen_urls) == 2

            with app.state.session_factory() as session:
                green_state = session.scalar(
                    select(UserJobState).where(UserJobState.job_id == "green-listed")
                )
                assert green_state is not None and green_state.notified_at is None
