"""Tests for SQLAlchemy models, Alembic migrations, and default seeding."""

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from outwall.database import Base, create_db_engine, create_session_factory
from outwall.models import (
    Company,
    Dossier,
    Job,
    ScoringQueueItem,
    ScoringWorkerState,
    Territory,
    User,
    UserJobState,
    UserSchedule,
)
from outwall.seed import seed_defaults

_BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_alembic_upgrade_and_downgrade_cycle(tmp_path: Path) -> None:
    db_path = tmp_path / "alembic_cycle.db"
    db_url = f"sqlite+pysqlite:///{db_path}"

    alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "head")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    assert {
        "companies",
        "jobs",
        "expeditions",
        "users",
        "territories",
        "user_job_states",
        "dossiers",
        "tailor_sessions",
        "worker_leases",
        "scoring_queue_items",
        "scoring_worker_state",
        "user_schedules",
    }.issubset(tables)
    ujs_cols = {col["name"] for col in insp.get_columns("user_job_states")}
    assert {
        "landing_odds",
        "notes",
        "scoring_provider",
        "scoring_model",
        "scored_at",
        "notified_at",
        "status_updated_at",
        "last_expedition_id",
        "applied_tailor_session_id",
    }.issubset(ujs_cols)
    exp_cols = {col["name"] for col in insp.get_columns("expeditions")}
    assert "trigger_source" in exp_cols
    tailor_cols = {col["name"] for col in insp.get_columns("tailor_sessions")}
    assert {
        "user_id",
        "job_id",
        "status",
        "gap_questions_json",
        "gap_answers_json",
        "tailored_content_json",
        "interview_prep_json",
        "pdf_path",
        "pdf_filename",
        "page_count",
    }.issubset(tailor_cols)
    dossier_cols = {col["name"] for col in insp.get_columns("dossiers")}
    assert {
        "skills_json",
        "verified_skills_json",
        "verified_facts_json",
        "education_json",
        "publications_json",
        "publication_records_json",
        "optional_academic_experience_json",
        "experience_highlights_json",
        "non_experience_guardrails_json",
        "years_of_experience",
        "yoe_green_max_overage",
        "yoe_amber_max_overage",
    }.issubset(dossier_cols)
    assert "workplace_type" in {col["name"] for col in insp.get_columns("jobs")}
    assert "remote_only" in {col["name"] for col in insp.get_columns("territories")}
    assert "requires_leetcode" in {col["name"] for col in insp.get_columns("companies")}
    engine.dispose()

    command.downgrade(alembic_cfg, "0009_jobs_posted_at")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    assert "requires_leetcode" not in {col["name"] for col in insp.get_columns("companies")}
    engine.dispose()

    command.downgrade(alembic_cfg, "0006_dossier_experience_guardrails")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    assert "workplace_type" not in {col["name"] for col in insp.get_columns("jobs")}
    assert "remote_only" not in {
        col["name"] for col in insp.get_columns("territories")
    }
    dossier_cols_after_0008 = {col["name"] for col in insp.get_columns("dossiers")}
    assert "optional_academic_experience_json" not in dossier_cols_after_0008
    assert "publication_records_json" not in dossier_cols_after_0008
    engine.dispose()

    command.downgrade(alembic_cfg, "0005_scheduled_expeditions")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    dossier_cols_after_0006 = {col["name"] for col in insp.get_columns("dossiers")}
    assert "years_of_experience" not in dossier_cols_after_0006
    assert "yoe_green_max_overage" not in dossier_cols_after_0006
    assert "yoe_amber_max_overage" not in dossier_cols_after_0006
    engine.dispose()

    command.downgrade(alembic_cfg, "0004_dossier_education_publications")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    assert "scoring_queue_items" not in set(insp.get_table_names())
    assert "user_schedules" not in set(insp.get_table_names())
    assert "worker_leases" not in set(insp.get_table_names())
    assert "notified_at" not in {col["name"] for col in insp.get_columns("user_job_states")}
    assert "trigger_source" not in {col["name"] for col in insp.get_columns("expeditions")}
    engine.dispose()

    command.downgrade(alembic_cfg, "0003_tailor_sessions")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    dossier_cols_after_0004 = {col["name"] for col in insp.get_columns("dossiers")}
    assert "education_json" not in dossier_cols_after_0004
    assert "publications_json" not in dossier_cols_after_0004
    engine.dispose()

    command.downgrade(alembic_cfg, "0002_dossier_and_flare_scoring")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    assert "tailor_sessions" not in set(insp.get_table_names())
    ujs_cols_after_0003 = {col["name"] for col in insp.get_columns("user_job_states")}
    assert "applied_tailor_session_id" not in ujs_cols_after_0003
    engine.dispose()

    command.downgrade(alembic_cfg, "0001_initial_schema")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    assert "dossiers" not in set(insp.get_table_names())
    ujs_cols_after_partial = {col["name"] for col in insp.get_columns("user_job_states")}
    assert "landing_odds" not in ujs_cols_after_partial
    assert "last_expedition_id" not in ujs_cols_after_partial
    engine.dispose()

    command.downgrade(alembic_cfg, "base")
    engine = create_db_engine(db_url)
    tables_after_downgrade = set(inspect(engine).get_table_names())
    assert "companies" not in tables_after_downgrade
    assert "jobs" not in tables_after_downgrade
    assert "user_job_states" not in tables_after_downgrade
    engine.dispose()

    command.upgrade(alembic_cfg, "head")
    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        seed_defaults(session)
        assert session.get(User, "local-default") is not None
        assert session.get(ScoringWorkerState, "local-default") is not None
        assert (
            session.scalar(
                select(UserSchedule).where(UserSchedule.user_id == "local-default")
            )
            is not None
        )
    engine.dispose()


def test_seed_defaults_is_idempotent(db_session: Session) -> None:
    seed_defaults(db_session)
    seed_defaults(db_session)

    users = db_session.scalars(select(User)).all()
    assert len(users) == 1
    assert users[0].id == "local-default"

    territories = db_session.scalars(
        select(Territory).where(Territory.user_id == "local-default")
    ).all()
    assert len(territories) == 8
    assert {t.slug for t in territories} == {
        "bay_area",
        "washington_us",
        "san_diego",
        "new_york",
        "vancouver_bc",
        "toronto_on",
        "remote_canada",
        "remote_us",
    }
    by_slug = {t.slug: t for t in territories}
    remote_canada = by_slug["remote_canada"]
    assert remote_canada.remote_only is True
    assert remote_canada.country == "CA"
    assert remote_canada.currency == "CAD"
    assert remote_canada.min_base_salary == 155000
    assert remote_canada.priority == 7
    assert remote_canada.state_abbrev is None
    remote_us = by_slug["remote_us"]
    assert remote_us.remote_only is True
    assert remote_us.country == "US"
    assert remote_us.currency == "USD"
    assert remote_us.min_base_salary == 165000
    assert remote_us.priority == 8
    assert remote_us.state_abbrev is None
    assert "united states" in remote_us.patterns_json
    assert "usa" in remote_us.patterns_json
    assert "us" in remote_us.patterns_json
    assert all(
        t.remote_only is False
        for t in territories
        if t.slug not in {"remote_canada", "remote_us"}
    )

    companies = db_session.scalars(select(Company)).all()
    assert len(companies) == 62
    by_id = {c.id: c for c in companies}
    assert "ciena" in by_id
    assert by_id["ciena"].connector_config_json["max_pages"] == 5
    assert by_id["aptiv"].connector_config_json["search_text"] == "Wind River"
    assert "palantir" not in by_id
    assert by_id["ditto"].connector_type == "ashby"
    assert by_id["alarmcom"].connector_type == "greenhouse"
    assert by_id["telesat"].connector_type == "lever"
    assert by_id["snap"].connector_type == "workday"
    assert by_id["akamai"].connector_config_json["site_number"] == "CX_1"
    assert by_id["microsoft"].connector_config_json["domain"] == "microsoft.com"
    assert (
        by_id["nokia"].connector_config_json["host"]
        == "fa-evmr-saasfaprod1.fa.ocs.oraclecloud.com"
    )
    assert (
        by_id["qualcomm"].connector_config_json["host"]
        == "qualcomm.eightfold.ai"
    )
    expected_new_companies = {
        "a10networks": (
            "workday",
            {
                "tenant": "osv_a10networks",
                "wd_instance": "wd503",
                "site": "A10CareerSite",
                "search_text": "",
                "limit": 20,
                "max_pages": 5,
            },
            False,
        ),
        "ericsson": (
            "eightfold",
            {
                "host": "jobs.ericsson.com",
                "domain": "ericsson.com",
                "search_text": "",
                "location": "",
                "max_pages": 10,
            },
            True,
        ),
        "ford": (
            "oracle_recruiting",
            {
                "host": "efds.fa.em5.oraclecloud.com",
                "site_number": "CX_1",
                "search_text": "",
                "limit": 100,
                "max_pages": 3,
            },
            True,
        ),
        "oracle": (
            "oracle_recruiting",
            {
                "host": "eeho.fa.us2.oraclecloud.com",
                "site_number": "CX_45001",
                "search_text": "",
                "limit": 100,
                "max_pages": 3,
            },
            True,
        ),
        "ribbon": (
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
    }
    for company_id, (connector_type, config, broad_portal) in (
        expected_new_companies.items()
    ):
        assert by_id[company_id].connector_type == connector_type
        assert by_id[company_id].connector_config_json == config
        assert by_id[company_id].broad_portal is broad_portal
        assert by_id[company_id].enabled is True
    expected_slice16_companies = {
        "applogicnetworks": (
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
        "drivenets": (
            "comeet",
            {
                "company_uid": "72.006",
                "token": "2769D81626762C4E762762C4EC4E1626",
            },
            False,
        ),
        "google": (
            "google_careers",
            {
                "query": "",
                "employer": "",
                "max_jobs": 500,
            },
            True,
        ),
        "netapp": (
            "eightfold",
            {
                "host": "netapp.eightfold.ai",
                "domain": "netapp.com",
                "api_mode": "apply_v2",
                "search_text": "",
                "location": "",
                "max_pages": 10,
            },
            True,
        ),
        "todyl": (
            "rippling",
            {"slug": "todyl-inc"},
            False,
        ),
        "uber": (
            "oracle_recruiting",
            {
                "host": "iaziqy.fa.ocs.oraclecloud.com",
                "site_number": "CX_1",
                "search_text": "",
                "limit": 100,
                "max_pages": 3,
            },
            True,
        ),
    }
    for company_id, (connector_type, config, broad_portal) in (
        expected_slice16_companies.items()
    ):
        assert by_id[company_id].connector_type == connector_type
        assert by_id[company_id].connector_config_json == config
        assert by_id[company_id].broad_portal is broad_portal
        assert by_id[company_id].enabled is True
    expected_serpapi_companies = {
        "amd": ("AMD software engineer", "AMD, Advanced Micro Devices"),
        "github": ("GitHub software engineer", "GitHub"),
        "keysight": ("Keysight software engineer", "Keysight, Keysight Technologies"),
        "meta": ("Meta software engineer", "Meta, Meta Platforms"),
        "molex": ("Molex software engineer", "Molex"),
        "siemens": ("Siemens software engineer", "Siemens"),
    }
    for company_id, (query, company_match) in expected_serpapi_companies.items():
        company = by_id[company_id]
        assert company.connector_type == "serpapi_google_jobs"
        assert company.broad_portal is True
        assert company.enabled is True
        cfg = company.connector_config_json
        assert cfg["query"] == query
        assert cfg["company_match"] == company_match
        assert cfg["location"] == "United States"
        assert cfg["gl"] == "us"
        assert cfg["hl"] == "en"
        assert cfg["chips"] == "date_posted:week"
        assert cfg["max_pages"] == 1
        assert cfg["min_refresh_hours"] == 24
        assert all(str(k).strip().lower() != "api_key" for k in cfg)
    assert all(c.enabled for c in companies)
    assert {c.connector_type for c in companies} == {
        "apple",
        "amazon",
        "workday",
        "greenhouse",
        "smartrecruiters",
        "lever",
        "ashby",
        "oracle_recruiting",
        "eightfold",
        "rippling",
        "comeet",
        "ukg_pro",
        "google_careers",
        "serpapi_google_jobs",
    }


def test_seed_defaults_adds_missing_companies_without_overwriting_existing(
    db_session: Session,
) -> None:
    seed_defaults(db_session)

    ciena = db_session.get(Company, "ciena")
    assert ciena is not None
    ciena.name = "Ciena Custom"
    ciena.connector_config_json = {
        "tenant": "custom",
        "wd_instance": "wd1",
        "site": "Jobs",
    }
    ciena.enabled = False
    ditto = db_session.get(Company, "ditto")
    assert ditto is not None
    db_session.delete(ditto)
    a10 = db_session.get(Company, "a10networks")
    assert a10 is not None
    db_session.delete(a10)
    db_session.add(
        Company(
            id="custom-co",
            name="Custom Co",
            connector_type="greenhouse",
            connector_config_json={"board_token": "custom"},
            enabled=True,
        )
    )
    db_session.commit()

    seed_defaults(db_session)
    db_session.refresh(ciena)

    assert ciena.name == "Ciena Custom"
    assert ciena.connector_config_json == {
        "tenant": "custom",
        "wd_instance": "wd1",
        "site": "Jobs",
    }
    assert ciena.enabled is False
    custom = db_session.get(Company, "custom-co")
    assert custom is not None
    assert custom.name == "Custom Co"
    restored = db_session.get(Company, "ditto")
    assert restored is not None
    assert restored.name == "Ditto"
    assert restored.connector_type == "ashby"
    restored_a10 = db_session.get(Company, "a10networks")
    assert restored_a10 is not None
    assert restored_a10.connector_type == "workday"
    assert restored_a10.connector_config_json == {
        "tenant": "osv_a10networks",
        "wd_instance": "wd503",
        "site": "A10CareerSite",
        "search_text": "",
        "limit": 20,
        "max_pages": 5,
    }
    assert len(db_session.scalars(select(Company)).all()) == 63


def test_seed_defaults_never_overwrites_existing_territories(db_session: Session) -> None:
    seed_defaults(db_session)
    rows = list(
        db_session.scalars(
            select(Territory).where(Territory.user_id == "local-default")
        ).all()
    )
    for row in rows:
        if row.slug != "toronto_on":
            db_session.delete(row)
    db_session.commit()

    seed_defaults(db_session)
    remaining = db_session.scalars(
        select(Territory).where(Territory.user_id == "local-default")
    ).all()
    assert [t.slug for t in remaining] == ["toronto_on"]


def test_unique_constraints_enforced(db_session: Session) -> None:
    seed_defaults(db_session)

    job1 = Job(
        company_id="apple",
        external_id="200555001",
        title="Kernel Engineer",
        location_raw="Cupertino, CA",
        locations_json=["Cupertino, CA"],
        url="https://jobs.apple.com/en-us/details/200555001",
    )
    db_session.add(job1)
    db_session.commit()

    dup_job = Job(
        company_id="apple",
        external_id="200555001",
        title="Duplicate",
        location_raw="Cupertino, CA",
        locations_json=["Cupertino, CA"],
        url="https://jobs.apple.com/en-us/details/200555001",
    )
    db_session.add(dup_job)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    dup_territory = Territory(
        id="dup-id",
        user_id="local-default",
        slug="bay_area",
        label="Duplicate Bay Area",
        country="US",
        currency="USD",
        min_base_salary=185000,
        priority=99,
    )
    db_session.add(dup_territory)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    state1 = UserJobState(
        user_id="local-default",
        job_id=job1.id,
        triage_status="pending_flare",
    )
    db_session.add(state1)
    db_session.commit()

    dup_state = UserJobState(
        user_id="local-default",
        job_id=job1.id,
        triage_status="saved",
    )
    db_session.add(dup_state)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    dossier1 = Dossier(user_id="local-default", headline="Systems Engineer")
    db_session.add(dossier1)
    db_session.commit()

    dup_dossier = Dossier(user_id="local-default", headline="Duplicate Dossier")
    db_session.add(dup_dossier)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_migration_0003_handles_precreated_tailor_sessions_table(tmp_path: Path) -> None:
    db_path = tmp_path / "precreated_tailor.db"
    db_url = f"sqlite+pysqlite:///{db_path}"

    alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "0002_dossier_and_flare_scoring")
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    engine.dispose()

    command.upgrade(alembic_cfg, "head")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    assert "tailor_sessions" in set(insp.get_table_names())
    tailor_indexes = {idx["name"] for idx in insp.get_indexes("tailor_sessions")}
    assert "ix_tailor_sessions_user_id" in tailor_indexes
    assert "ix_tailor_sessions_job_id" in tailor_indexes
    ujs_cols = {col["name"] for col in insp.get_columns("user_job_states")}
    assert "applied_tailor_session_id" in ujs_cols
    dossier_cols = {col["name"] for col in insp.get_columns("dossiers")}
    assert {"education_json", "publications_json"}.issubset(dossier_cols)
    engine.dispose()


def test_migration_0004_handles_precreated_dossier_columns(tmp_path: Path) -> None:
    db_path = tmp_path / "precreated_dossier_cols.db"
    db_url = f"sqlite+pysqlite:///{db_path}"

    alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "0003_tailor_sessions")
    engine = create_db_engine(db_url)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "ALTER TABLE dossiers ADD COLUMN education_json JSON NOT NULL DEFAULT '[]'"
        )
        conn.exec_driver_sql(
            "ALTER TABLE dossiers ADD COLUMN publications_json JSON NOT NULL DEFAULT '[]'"
        )
    engine.dispose()

    command.upgrade(alembic_cfg, "head")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    dossier_cols = {col["name"] for col in insp.get_columns("dossiers")}
    assert {"education_json", "publications_json"}.issubset(dossier_cols)
    engine.dispose()


def test_migration_0006_handles_precreated_dossier_yoe_columns(tmp_path: Path) -> None:
    db_path = tmp_path / "precreated_dossier_yoe_cols.db"
    db_url = f"sqlite+pysqlite:///{db_path}"

    alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "0005_scheduled_expeditions")
    engine = create_db_engine(db_url)
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE dossiers ADD COLUMN years_of_experience FLOAT")
        conn.exec_driver_sql(
            "ALTER TABLE dossiers ADD COLUMN yoe_green_max_overage INTEGER NOT NULL DEFAULT 2"
        )
        conn.exec_driver_sql(
            "ALTER TABLE dossiers ADD COLUMN yoe_amber_max_overage INTEGER NOT NULL DEFAULT 4"
        )
    engine.dispose()

    command.upgrade(alembic_cfg, "head")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    dossier_cols = {col["name"] for col in insp.get_columns("dossiers")}
    assert {
        "years_of_experience",
        "yoe_green_max_overage",
        "yoe_amber_max_overage",
    }.issubset(dossier_cols)
    engine.dispose()


def test_migration_0008_handles_precreated_original_yaml_columns(tmp_path: Path) -> None:
    db_path = tmp_path / "precreated_dossier_original_yaml_cols.db"
    db_url = f"sqlite+pysqlite:///{db_path}"

    alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "0007_remote_territories")
    engine = create_db_engine(db_url)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "ALTER TABLE dossiers ADD COLUMN optional_academic_experience_json "
            "JSON NOT NULL DEFAULT '{}'"
        )
        conn.exec_driver_sql(
            "ALTER TABLE dossiers ADD COLUMN publication_records_json "
            "JSON NOT NULL DEFAULT '[]'"
        )
    engine.dispose()

    command.upgrade(alembic_cfg, "head")
    engine = create_db_engine(db_url)
    insp = inspect(engine)
    dossier_cols = {col["name"] for col in insp.get_columns("dossiers")}
    assert {
        "optional_academic_experience_json",
        "publication_records_json",
    }.issubset(dossier_cols)
    engine.dispose()


def test_sqlite_file_engine_enables_wal_and_busy_timeout(tmp_path: Path) -> None:
    db_path = tmp_path / "wal_check.db"
    engine = create_db_engine(f"sqlite+pysqlite:///{db_path}")
    with engine.connect() as conn:
        journal_mode = conn.exec_driver_sql("PRAGMA journal_mode").scalar_one()
        busy_timeout = conn.exec_driver_sql("PRAGMA busy_timeout").scalar_one()
        foreign_keys = conn.exec_driver_sql("PRAGMA foreign_keys").scalar_one()
    assert str(journal_mode).lower() == "wal"
    assert int(busy_timeout) == 5000
    assert int(foreign_keys) == 1
    engine.dispose()


def test_scoring_queue_unique_constraint_enforced(db_session: Session) -> None:
    seed_defaults(db_session)
    job = Job(
        company_id="apple",
        external_id="queue-dup-1",
        title="Systems Engineer",
        location_raw="Cupertino, CA",
        locations_json=["Cupertino, CA"],
        url="https://jobs.apple.com/en-us/details/queue-dup-1",
    )
    db_session.add(job)
    db_session.flush()

    db_session.add(ScoringQueueItem(user_id="local-default", job_id=job.id, priority_score=80))
    db_session.commit()

    db_session.add(ScoringQueueItem(user_id="local-default", job_id=job.id, priority_score=90))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_seed_defaults_pretags_leetcode_companies_without_overwriting(
    db_session: Session,
) -> None:
    expected_leetcode = {
        "amazon",
        "apple",
        "arista",
        "broadcom",
        "cisco",
        "crowdstrike",
        "databricks",
        "datadog",
        "fortinet",
        "google",
        "meta",
        "microsoft",
        "netskope",
        "nvidia",
        "oracle",
        "paloaltonetworks",
        "purestorage",
        "qualcomm",
        "samsung",
        "snap",
        "uber",
        "zscaler",
    }
    seed_defaults(db_session)
    companies = db_session.scalars(select(Company)).all()
    assert len(companies) == 62
    tagged = {c.id for c in companies if c.requires_leetcode}
    untagged = {c.id for c in companies if not c.requires_leetcode}
    assert tagged == expected_leetcode
    assert len(untagged) == 40

    # Manual toggles survive re-seeding.
    apple = db_session.get(Company, "apple")
    cloudflare = db_session.get(Company, "cloudflare")
    assert apple is not None and cloudflare is not None
    apple.requires_leetcode = False
    cloudflare.requires_leetcode = True
    db_session.commit()

    seed_defaults(db_session)
    db_session.refresh(apple)
    db_session.refresh(cloudflare)
    assert apple.requires_leetcode is False
    assert cloudflare.requires_leetcode is True


def test_migration_0010_backfills_present_leetcode_companies_and_skips_missing(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "migration_0010.db"
    db_url = f"sqlite+pysqlite:///{db_path}"

    alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "0009_jobs_posted_at")
    engine = create_db_engine(db_url)
    with engine.begin() as conn:
        # Insert a subset (meta intentionally absent to verify absent-ID safety).
        conn.exec_driver_sql(
            "INSERT INTO companies (id, name, connector_type, connector_config_json, "
            "broad_portal, enabled) VALUES "
            "('apple', 'Apple', 'apple', '{}', 1, 1), "
            "('nvidia', 'NVIDIA', 'workday', '{}', 0, 1), "
            "('cloudflare', 'Cloudflare', 'greenhouse', '{}', 0, 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO jobs (id, company_id, external_id, title, location_raw, "
            "locations_json, url, first_seen_at, last_seen_at) VALUES "
            "('preserve-job-1', 'apple', 'ext-1', 'Kernel Engineer', 'CA', '[]', "
            "'https://example.test/1', '2026-12-18 09:00:00', '2026-12-18 09:00:00')"
        )
    engine.dispose()

    command.upgrade(alembic_cfg, "head")
    engine = create_db_engine(db_url)
    with engine.connect() as conn:
        rows = dict(
            conn.exec_driver_sql(
                "SELECT id, requires_leetcode FROM companies"
            ).all()
        )
        preserved_jobs = conn.exec_driver_sql(
            "SELECT id FROM jobs"
        ).scalars().all()
    assert bool(rows["apple"]) is True
    assert bool(rows["nvidia"]) is True
    assert bool(rows["cloudflare"]) is False
    assert preserved_jobs == ["preserve-job-1"]
    engine.dispose()

    # Manual toggle persists across re-running upgrade head.
    engine = create_db_engine(db_url)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE companies SET requires_leetcode = 0 WHERE id = 'apple'"
        )
    engine.dispose()

    command.upgrade(alembic_cfg, "head")
    engine = create_db_engine(db_url)
    with engine.connect() as conn:
        apple_val = conn.exec_driver_sql(
            "SELECT requires_leetcode FROM companies WHERE id = 'apple'"
        ).scalar_one()
    assert bool(apple_val) is False
    engine.dispose()
