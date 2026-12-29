"""Tests for posted-date normalization and the migration 0009 backfill."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from outwall.connectors.dates import parse_posted_at
from outwall.database import create_db_engine

_BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_parse_posted_at_iso_and_named_month_formats() -> None:
    assert parse_posted_at("2026-12-10") == datetime(2026, 12, 10, tzinfo=UTC)
    assert parse_posted_at("2026-12-10T18:00:00Z") == datetime(
        2026, 12, 10, 18, tzinfo=UTC
    )
    assert parse_posted_at("2026-12-08T15:30:00.000Z") == datetime(
        2026, 12, 8, 15, 30, tzinfo=UTC
    )
    assert parse_posted_at("2026-12-09T10:00:00+02:00") == datetime(
        2026, 12, 9, 8, tzinfo=UTC
    )
    assert parse_posted_at("December 11, 2026") == datetime(
        2026, 12, 11, tzinfo=UTC
    )


def test_parse_posted_at_epoch_seconds_and_milliseconds() -> None:
    expected = datetime.fromtimestamp(1796900000, tz=UTC)
    assert parse_posted_at("1796900000000") == expected
    assert parse_posted_at("1796900000") == expected


def test_parse_posted_at_workday_relative_phrases() -> None:
    now = datetime(2026, 12, 21, 15, 30, tzinfo=UTC)
    assert parse_posted_at("Posted Today", now=now) == datetime(
        2026, 12, 21, tzinfo=UTC
    )
    assert parse_posted_at("posted today", now=now) == datetime(
        2026, 12, 21, tzinfo=UTC
    )
    assert parse_posted_at("Posted Yesterday", now=now) == datetime(
        2026, 12, 20, tzinfo=UTC
    )
    assert parse_posted_at("Posted 2 Days Ago", now=now) == datetime(
        2026, 12, 19, tzinfo=UTC
    )
    assert parse_posted_at("Posted 30+ Days Ago", now=now) == datetime(
        2026, 11, 21, tzinfo=UTC
    )
    naive_now = datetime(2026, 12, 21, 23, 59)
    assert parse_posted_at("Posted 3 Days Ago", now=naive_now) == datetime(
        2026, 12, 18, tzinfo=UTC
    )


def test_parse_posted_at_google_jobs_relative_phrases() -> None:
    now = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
    assert parse_posted_at("Today", now=now) == datetime(2026, 12, 27, tzinfo=UTC)
    assert parse_posted_at("Yesterday", now=now) == datetime(2026, 12, 26, tzinfo=UTC)
    assert parse_posted_at("45 minutes ago", now=now) == datetime(
        2026, 12, 27, 17, 15, tzinfo=UTC
    )
    assert parse_posted_at("12 hours ago", now=now) == datetime(
        2026, 12, 27, 6, 0, tzinfo=UTC
    )
    assert parse_posted_at("1 day ago", now=now) == datetime(2026, 12, 26, tzinfo=UTC)
    assert parse_posted_at("3 days ago", now=now) == datetime(2026, 12, 24, tzinfo=UTC)
    assert parse_posted_at("2 weeks ago", now=now) == datetime(2026, 12, 13, tzinfo=UTC)
    assert parse_posted_at("1 month ago", now=now) == datetime(2026, 11, 27, tzinfo=UTC)
    assert parse_posted_at("30+ days ago", now=now) == datetime(2026, 11, 27, tzinfo=UTC)


@pytest.mark.parametrize(
    "raw",
    [None, "", "   ", "Posted Soon", "next week", "not-a-date"],
)
def test_parse_posted_at_returns_none_for_blank_or_unknown(raw: str | None) -> None:
    assert parse_posted_at(raw) is None


def test_migration_0009_backfills_posted_at(tmp_path: Path) -> None:
    db_path = tmp_path / "backfill.db"
    db_url = f"sqlite+pysqlite:///{db_path}"

    alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(alembic_cfg, "0008_dossier_original_yaml_fields")

    engine = create_db_engine(db_url)
    companies = sa.table(
        "companies",
        sa.column("id", sa.String),
        sa.column("name", sa.String),
        sa.column("connector_type", sa.String),
        sa.column("connector_config_json", sa.JSON),
        sa.column("broad_portal", sa.Boolean),
        sa.column("enabled", sa.Boolean),
    )
    jobs = sa.table(
        "jobs",
        sa.column("id", sa.String),
        sa.column("company_id", sa.String),
        sa.column("external_id", sa.String),
        sa.column("title", sa.String),
        sa.column("location_raw", sa.String),
        sa.column("locations_json", sa.JSON),
        sa.column("url", sa.String),
        sa.column("posted_date", sa.String),
        sa.column("first_seen_at", sa.DateTime),
        sa.column("last_seen_at", sa.DateTime),
    )
    last_seen = datetime(2026, 12, 18, 9, 0, 0)
    rows = [
        ("job-iso", "iso", "2026-12-10"),
        ("job-named", "named", "December 11, 2026"),
        ("job-epoch", "epoch", "1796900000000"),
        ("job-workday", "workday", "Posted 2 Days Ago"),
        ("job-blank", "blank", "   "),
        ("job-unknown", "unknown", "soon-ish"),
    ]
    with engine.begin() as conn:
        conn.execute(
            companies.insert().values(
                id="apple",
                name="Apple",
                connector_type="apple",
                connector_config_json={},
                broad_portal=False,
                enabled=True,
            )
        )
        for job_id, ext_id, posted_date in rows:
            conn.execute(
                jobs.insert().values(
                    id=job_id,
                    company_id="apple",
                    external_id=ext_id,
                    title="Role",
                    location_raw="Canada",
                    locations_json=["Canada"],
                    url="https://example.test/job",
                    posted_date=posted_date,
                    first_seen_at=last_seen,
                    last_seen_at=last_seen,
                )
            )
    engine.dispose()

    command.upgrade(alembic_cfg, "head")
    engine = create_db_engine(db_url)
    lookup = sa.table(
        "jobs",
        sa.column("id", sa.String),
        sa.column("posted_date", sa.String),
        sa.column("posted_at", sa.DateTime),
    )
    with engine.connect() as conn:
        fetched = {
            row.id: (row.posted_date, row.posted_at)
            for row in conn.execute(sa.select(lookup)).all()
        }
    assert fetched["job-iso"] == ("2026-12-10", datetime(2026, 12, 10, 0, 0))
    assert fetched["job-named"] == (
        "December 11, 2026",
        datetime(2026, 12, 11, 0, 0),
    )
    assert fetched["job-epoch"] == (
        "1796900000000",
        datetime.fromtimestamp(1796900000, tz=UTC).replace(tzinfo=None),
    )
    assert fetched["job-workday"] == (
        "Posted 2 Days Ago",
        datetime(2026, 12, 16, 0, 0),
    )
    assert fetched["job-blank"] == ("   ", None)
    assert fetched["job-unknown"] == ("soon-ish", None)
    engine.dispose()

    command.downgrade(alembic_cfg, "0008_dossier_original_yaml_fields")
    engine = create_db_engine(db_url)
    cols = {col["name"] for col in sa.inspect(engine).get_columns("jobs")}
    assert "posted_at" not in cols
    engine.dispose()
