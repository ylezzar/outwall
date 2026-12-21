"""Shared pytest fixtures and offline network guard."""

from collections.abc import Generator
from pathlib import Path

import httpx
import pytest
from sqlalchemy.orm import Session

from outwall.config import get_settings
from outwall.database import Base, create_db_engine, create_session_factory


@pytest.fixture(autouse=True)
def disable_background_workers_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[None, None, None]:
    """Keep background worker/scheduler threads off unless a test enables them."""
    monkeypatch.setenv("OUTWALL_WORKERS_ENABLED", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def isolate_backup_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[None, None, None]:
    """Keep test-generated database snapshots isolated from data/backups."""
    monkeypatch.setenv("OUTWALL_BACKUP_DIR", str(tmp_path / "backups"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def isolate_tailor_output_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[None, None, None]:
    """Keep test-generated tailored PDFs and headers isolated from data/resumes."""
    monkeypatch.setenv("OUTWALL_TAILOR_OUTPUT_DIR", str(tmp_path / "resumes"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def block_live_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent any real outbound HTTP requests during tests (MockTransport still works)."""

    def _blocked_sync(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        raise RuntimeError(f"Live network access blocked in tests: {request.method} {request.url}")

    async def _blocked_async(
        self: httpx.AsyncHTTPTransport, request: httpx.Request
    ) -> httpx.Response:
        raise RuntimeError(f"Live network access blocked in tests: {request.method} {request.url}")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _blocked_sync)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _blocked_async)


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Provide an isolated SQLite database session per test."""
    db_path = tmp_path / "test_outwall.db"
    engine = create_db_engine(f"sqlite+pysqlite:///{db_path}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
