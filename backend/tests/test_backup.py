"""Offline tests for periodic local SQLite database snapshots."""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from outwall.config import Settings, get_settings
from outwall.main import create_app
from outwall.services import backup as backup_module
from outwall.services.backup import (
    BackupIntegrityError,
    create_snapshot,
    newest_snapshot,
    prune_snapshots,
)
from outwall.worker.backup import BackupWorker


def _make_db(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, body TEXT)")
        conn.execute("DELETE FROM notes")
        conn.execute("INSERT INTO notes (body) VALUES ('seeded-row')")
        conn.commit()
    finally:
        conn.close()
    return path


def _make_worker(
    db_path: Path,
    backup_dir: Path,
    *,
    interval_hours: float = 24.0,
    keep: int = 7,
    enabled: bool = True,
    clock_fn: object | None = None,
) -> BackupWorker:
    database_url = f"sqlite+pysqlite:///{db_path}"
    settings = Settings(
        database_url=database_url,
        backup_enabled=enabled,
        backup_dir=backup_dir,
        backup_interval_hours=interval_hours,
        backup_keep=keep,
        backup_poll_seconds=1.0,
    )
    return BackupWorker(
        database_url=database_url,
        settings=settings,
        clock_fn=clock_fn,  # type: ignore[arg-type]
    )


def test_snapshot_includes_wal_writes_and_is_single_file(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "outwall.db"
    db_path.parent.mkdir(parents=True)
    writer = sqlite3.connect(str(db_path))
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        writer.commit()
        writer.execute("INSERT INTO notes (body) VALUES ('wal-only-row')")
        writer.commit()

        wal_path = db_path.with_name(db_path.name + "-wal")
        assert wal_path.exists() and wal_path.stat().st_size > 0

        backup_dir = tmp_path / "backups"
        snapshot = create_snapshot(
            db_path,
            backup_dir,
            now=datetime(2026, 12, 21, 2, 0, tzinfo=UTC),
        )
        assert snapshot.name == "outwall-20261221-020000.db"
        assert not snapshot.with_name(snapshot.name + "-wal").exists()
        assert not snapshot.with_name(snapshot.name + "-shm").exists()

        reader = sqlite3.connect(str(snapshot))
        try:
            assert reader.execute("SELECT body FROM notes").fetchall() == [("wal-only-row",)]
            assert reader.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert reader.execute("PRAGMA journal_mode").fetchone()[0].lower() == "delete"
        finally:
            reader.close()

        # Source stays usable after the online backup.
        writer.execute("INSERT INTO notes (body) VALUES ('after-snapshot')")
        writer.commit()
        assert writer.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 2
    finally:
        writer.close()


def test_snapshot_name_collision_appends_numeric_suffix(tmp_path: Path) -> None:
    db_path = _make_db(tmp_path / "collision.db")
    backup_dir = tmp_path / "backups"
    stamp = datetime(2026, 12, 21, 2, 0, tzinfo=UTC)
    first = create_snapshot(db_path, backup_dir, now=stamp)
    second = create_snapshot(db_path, backup_dir, now=stamp)
    assert first.name == "outwall-20261221-020000.db"
    assert second.name == "outwall-20261221-020000-1.db"


def test_home_relative_backup_dir_expands_and_writes_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv(
        "OUTWALL_BACKUP_DIR",
        "~/Library/Mobile Documents/com~apple~CloudDocs/Outwall Backups",
    )
    settings = Settings(_env_file=None)
    expected_dir = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "Outwall Backups"
    assert settings.backup_dir == expected_dir

    db_path = _make_db(tmp_path / "home-backup.db")
    worker = BackupWorker(
        database_url=f"sqlite+pysqlite:///{db_path}",
        settings=settings,
    )
    snapshot = worker.tick(now=datetime(2026, 12, 21, 2, 0, tzinfo=UTC))
    assert snapshot is not None
    assert snapshot.parent == expected_dir
    conn = sqlite3.connect(str(snapshot))
    try:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute("SELECT body FROM notes").fetchall() == [("seeded-row",)]
    finally:
        conn.close()


def test_snapshot_works_in_backup_dir_with_spaces(tmp_path: Path) -> None:
    db_path = _make_db(tmp_path / "spaces.db")
    backup_dir = (
        tmp_path
        / "Library"
        / "Mobile Documents"
        / "com~apple~CloudDocs"
        / "Outwall Backups"
    )
    snapshot = create_snapshot(
        db_path,
        backup_dir,
        now=datetime(2026, 12, 21, 2, 0, tzinfo=UTC),
    )
    assert snapshot.parent == backup_dir
    assert snapshot.is_file()
    conn = sqlite3.connect(str(snapshot))
    try:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    finally:
        conn.close()


def test_snapshot_copy_failure_cleans_temp_file_and_keeps_existing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = _make_db(tmp_path / "failure.db")
    backup_dir = tmp_path / "backups"
    stamp = datetime(2026, 12, 21, 2, 0, tzinfo=UTC)
    existing = create_snapshot(db_path, backup_dir, now=stamp)

    def fail_copy(source_path: Path, temp_path: Path) -> None:
        Path(temp_path).write_bytes(b"partial")
        raise RuntimeError("disk full")

    monkeypatch.setattr(backup_module, "_copy_sqlite_database", fail_copy)
    with pytest.raises(RuntimeError, match="disk full"):
        create_snapshot(db_path, backup_dir, now=stamp + timedelta(hours=1))

    assert [entry.name for entry in backup_dir.iterdir()] == [existing.name]
    assert not any(entry.name.endswith(".tmp") for entry in backup_dir.iterdir())


def test_snapshot_integrity_failure_removes_temp_and_publishes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = _make_db(tmp_path / "integrity.db")
    backup_dir = tmp_path / "backups"

    def fail_integrity(temp_path: Path) -> None:
        raise BackupIntegrityError("corrupt copy")

    monkeypatch.setattr(backup_module, "_verify_snapshot", fail_integrity)
    with pytest.raises(BackupIntegrityError, match="corrupt copy"):
        create_snapshot(db_path, backup_dir, now=datetime(2026, 12, 21, 2, 0, tzinfo=UTC))

    assert backup_dir.is_dir()
    assert list(backup_dir.iterdir()) == []


def test_tick_respects_interval_and_restart_state(tmp_path: Path) -> None:
    db_path = _make_db(tmp_path / "interval.db")
    backup_dir = tmp_path / "backups"
    start = datetime(2026, 12, 21, 2, 0, tzinfo=UTC)
    worker = _make_worker(db_path, backup_dir, interval_hours=24.0)

    first = worker.tick(now=start)
    assert first is not None
    assert first.name == "outwall-20261221-020000.db"
    assert worker.tick(now=start + timedelta(hours=23)) is None

    second = worker.tick(now=start + timedelta(hours=24))
    assert second is not None
    assert second != first

    # A fresh worker (restart) sees the existing snapshot and does not duplicate it.
    restarted = _make_worker(db_path, backup_dir, interval_hours=24.0)
    assert restarted.tick(now=start + timedelta(hours=25)) is None
    third = restarted.tick(now=start + timedelta(hours=48))
    assert third is not None
    assert newest_snapshot(backup_dir) == third


def test_retention_prunes_only_worker_snapshots(tmp_path: Path) -> None:
    db_path = _make_db(tmp_path / "retention.db")
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir(parents=True)
    manual_names = [
        "outwall-docker-2026-12-17.db",
        "outwall-local-2026-12-16.db",
        "notes.txt",
    ]
    for name in manual_names:
        (backup_dir / name).write_text("keep", encoding="utf-8")

    start = datetime(2026, 12, 21, 2, 0, tzinfo=UTC)
    worker = _make_worker(db_path, backup_dir, interval_hours=1.0, keep=2)
    created = [worker.tick(now=start + timedelta(hours=offset)) for offset in range(4)]
    assert all(path is not None for path in created)
    created_paths = [path for path in created if path is not None]

    remaining_worker = sorted(
        entry.name for entry in backup_dir.iterdir() if entry.name.startswith("outwall-2026")
    )
    assert remaining_worker == sorted(path.name for path in created_paths[-2:])
    for name in manual_names:
        assert (backup_dir / name).read_text(encoding="utf-8") == "keep"


def test_overlapping_tick_does_not_start_second_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = _make_db(tmp_path / "overlap.db")
    backup_dir = tmp_path / "backups"
    start = datetime(2026, 12, 21, 2, 0, tzinfo=UTC)
    started = threading.Event()
    release = threading.Event()
    original_copy = backup_module._copy_sqlite_database

    def slow_copy(source_path: Path, temp_path: Path) -> None:
        started.set()
        assert release.wait(timeout=5.0)
        original_copy(source_path, temp_path)

    monkeypatch.setattr(backup_module, "_copy_sqlite_database", slow_copy)
    worker = _make_worker(db_path, backup_dir, interval_hours=1.0)

    results: list[Path | None] = []
    thread = threading.Thread(target=lambda: results.append(worker.tick(now=start)))
    thread.start()
    assert started.wait(timeout=5.0)
    try:
        assert worker.tick(now=start + timedelta(hours=1)) is None
    finally:
        release.set()
        thread.join(timeout=5.0)
    assert results and results[0] is not None
    assert [entry.name for entry in backup_dir.iterdir()] == [results[0].name]


def test_worker_isolates_unavailable_backup_dir_and_retries(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    db_path = _make_db(tmp_path / "unavailable.db")
    blocker = tmp_path / "blocked-parent"
    blocker.write_text("not a directory", encoding="utf-8")
    backup_dir = blocker / "Outwall Backups"
    worker = _make_worker(db_path, backup_dir, interval_hours=1.0)
    start = datetime(2026, 12, 21, 2, 0, tzinfo=UTC)

    with caplog.at_level(logging.ERROR):
        assert worker.tick(now=start) is None
    assert any("Database snapshot failed" in record.message for record in caplog.records)
    assert worker.current_status() == "idle"
    assert not backup_dir.exists()

    blocker.unlink()
    retry = worker.tick(now=start + timedelta(seconds=1))
    assert retry is not None
    assert retry.parent == backup_dir


def test_worker_skips_disabled_missing_memory_and_postgres(tmp_path: Path) -> None:
    start = datetime(2026, 12, 21, 2, 0, tzinfo=UTC)
    db_path = _make_db(tmp_path / "enabled.db")

    disabled_dir = tmp_path / "disabled-backups"
    disabled = _make_worker(db_path, disabled_dir, enabled=False)
    assert disabled.tick(now=start) is None
    assert not disabled_dir.exists()

    missing_path = tmp_path / "missing.db"
    missing_dir = tmp_path / "missing-backups"
    missing = _make_worker(missing_path, missing_dir)
    assert missing.tick(now=start) is None
    assert not missing_path.exists()
    assert not missing_dir.exists()

    noop_dir = tmp_path / "noop-backups"
    for database_url in (
        "sqlite+pysqlite:///:memory:",
        "postgresql+psycopg://outwall:outwall@localhost:5432/outwall",
    ):
        settings = Settings(
            database_url=database_url,
            backup_enabled=True,
            backup_dir=noop_dir,
            backup_interval_hours=1.0,
            backup_keep=1,
            backup_poll_seconds=1.0,
        )
        worker = BackupWorker(database_url=database_url, settings=settings)
        assert worker.tick(now=start) is None
    assert not noop_dir.exists()


def test_backup_settings_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    for key in (
        "OUTWALL_BACKUP_ENABLED",
        "OUTWALL_BACKUP_DIR",
        "OUTWALL_BACKUP_INTERVAL_HOURS",
        "OUTWALL_BACKUP_KEEP",
        "OUTWALL_BACKUP_POLL_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)
    settings = Settings()
    assert settings.backup_enabled is True
    assert settings.backup_dir == Path("data/backups")
    assert settings.backup_interval_hours == 24.0
    assert settings.backup_keep == 7
    assert settings.backup_poll_seconds == 60.0


@pytest.mark.parametrize(
    "overrides",
    [
        {"backup_keep": 0},
        {"backup_interval_hours": 0},
        {"backup_interval_hours": -1},
        {"backup_poll_seconds": 0},
    ],
)
def test_backup_settings_validation(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Settings(**overrides)


def test_prune_snapshots_is_noop_within_keep(tmp_path: Path) -> None:
    db_path = _make_db(tmp_path / "prune.db")
    backup_dir = tmp_path / "backups"
    stamp = datetime(2026, 12, 21, 2, 0, tzinfo=UTC)
    first = create_snapshot(db_path, backup_dir, now=stamp)
    second = create_snapshot(db_path, backup_dir, now=stamp + timedelta(hours=1))
    assert prune_snapshots(backup_dir, 2) == []
    assert sorted(path.name for path in backup_dir.iterdir()) == sorted(
        [first.name, second.name]
    )


def test_app_lifespan_starts_and_stops_backup_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "app.db"
    backup_dir = tmp_path / "app-backups"
    monkeypatch.setenv("OUTWALL_WORKERS_ENABLED", "true")
    monkeypatch.setenv("OUTWALL_BACKUP_ENABLED", "true")
    monkeypatch.setenv("OUTWALL_BACKUP_DIR", str(backup_dir))
    monkeypatch.setenv("OUTWALL_BACKUP_INTERVAL_HOURS", "24")
    monkeypatch.setenv("OUTWALL_BACKUP_KEEP", "2")
    monkeypatch.setenv("OUTWALL_BACKUP_POLL_SECONDS", "1")
    get_settings.cache_clear()

    app = create_app(
        database_url=f"sqlite+pysqlite:///{db_path}",
        enable_background_workers=True,
    )
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        worker = app.state.backup_worker
        assert worker.current_status() == "running"

        deadline = time.monotonic() + 5.0
        snapshots: list[Path] = []
        while time.monotonic() < deadline:
            snapshots = sorted(backup_dir.glob("outwall-*.db"))
            if snapshots:
                break
            time.sleep(0.02)

        assert len(snapshots) == 1
        conn = sqlite3.connect(str(snapshots[0]))
        try:
            assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        finally:
            conn.close()

    assert worker.current_status() == "stopped"
