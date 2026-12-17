"""FastAPI application entrypoint and lifecycle setup."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from outwall import models  # noqa: F401
from outwall.api.routes_companies import router as companies_router
from outwall.api.routes_dossier import router as dossier_router
from outwall.api.routes_expeditions import router as expeditions_router
from outwall.api.routes_health import router as health_router
from outwall.api.routes_jobs import router as jobs_router
from outwall.api.routes_tailor import router as tailor_router
from outwall.api.routes_territories import router as territories_router
from outwall.config import get_settings
from outwall.connectors import PoliteHttpClient
from outwall.database import Base, create_db_engine, create_session_factory
from outwall.seed import seed_defaults


def create_app(
    *,
    database_url: str | None = None,
    http_client: PoliteHttpClient | None = None,
    llm_http_client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    settings = get_settings()
    resolved_db_url = database_url or settings.database_url
    owns_http_client = http_client is None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_db_engine(resolved_db_url)
        Base.metadata.create_all(engine)
        session_factory = create_session_factory(engine)
        with session_factory() as session:
            seed_defaults(session, settings.seed_file)

        client = http_client or PoliteHttpClient(
            timeout_seconds=settings.http_timeout_seconds,
            min_interval_seconds=settings.http_min_interval_seconds,
        )
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.http_client = client
        app.state.llm_http_client = llm_http_client
        app.state.sleep_fn = sleep_fn
        app.state.default_user_id = settings.default_user_id
        try:
            yield
        finally:
            if owns_http_client:
                client.close()
            engine.dispose()

    application = FastAPI(
        title="Outwall API",
        version="0.1.0",
        description=(
            "High-signal job discovery, regional salary-parity filtering, "
            "and expedition telemetry API."
        ),
        lifespan=lifespan,
    )

    allowed_origins = (
        cors_origins if cors_origins is not None else settings.cors_origins_list
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(companies_router)
    application.include_router(territories_router)
    application.include_router(dossier_router)
    application.include_router(expeditions_router)
    application.include_router(jobs_router)
    application.include_router(tailor_router)

    return application


app = create_app()
