"""FastAPI dependency providers."""

from __future__ import annotations

from collections.abc import Callable, Generator

import httpx
from fastapi import Request
from sqlalchemy.orm import Session

from outwall.connectors.http_client import PoliteHttpClient


def get_db(request: Request) -> Generator[Session, None, None]:
    """Yield a database session from the app-scoped session factory."""
    session_factory = request.app.state.session_factory
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def get_http_client(request: Request) -> PoliteHttpClient:
    """Return the app-scoped polite HTTP client."""
    return request.app.state.http_client


def get_current_user_id(request: Request) -> str:
    """Return the active user ID (local-default for Day 1)."""
    return request.app.state.default_user_id


def get_llm_http_client(request: Request) -> httpx.Client | None:
    """Return optional injected httpx.Client for LLM scoring (used in tests)."""
    return getattr(request.app.state, "llm_http_client", None)


def get_sleep_fn(request: Request) -> Callable[[float], None] | None:
    """Return optional injected sleep callable for retry/backoff tests."""
    return getattr(request.app.state, "sleep_fn", None)
