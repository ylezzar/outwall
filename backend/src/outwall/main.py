"""FastAPI application entrypoint and lifecycle setup."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from outwall import models  # noqa: F401
from outwall.api.routes_companies import router as companies_router
from outwall.api.routes_dossier import router as dossier_router
from outwall.api.routes_expeditions import router as expeditions_router
from outwall.api.routes_health import router as health_router
from outwall.api.routes_jobs import router as jobs_router
from outwall.api.routes_schedule import router as schedule_router
from outwall.api.routes_scoring_queue import router as scoring_queue_router
from outwall.api.routes_tailor import router as tailor_router
from outwall.api.routes_territories import router as territories_router
from outwall.config import get_settings
from outwall.connectors import PoliteHttpClient
from outwall.database import Base, create_db_engine, create_session_factory
from outwall.seed import seed_defaults
from outwall.worker.backup import BackupWorker
from outwall.worker.runner import ScoringWorker
from outwall.worker.scheduler import ExpeditionScheduler

_RESERVED_API_PREFIXES = ("api/", "health", "docs", "redoc", "openapi.json")


def create_app(
    *,
    database_url: str | None = None,
    http_client: PoliteHttpClient | None = None,
    llm_http_client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    cors_origins: list[str] | None = None,
    enable_background_workers: bool | None = None,
    notification_http_client: httpx.Client | None = None,
    smtp_factory: Callable[..., Any] | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    settings = get_settings()
    resolved_db_url = database_url or settings.database_url
    owns_http_client = http_client is None
    workers_enabled = (
        enable_background_workers
        if enable_background_workers is not None
        else settings.workers_enabled
    )
    resolved_static_dir = static_dir if static_dir is not None else settings.static_dir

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
            workday_min_interval_seconds=settings.workday_min_interval_seconds,
            workday_cooldown_seconds=settings.workday_cooldown_seconds,
            workday_circuit_threshold=settings.workday_circuit_threshold,
        )
        worker = ScoringWorker(
            session_factory=session_factory,
            settings=settings,
            llm_http_client=llm_http_client,
            notification_http_client=notification_http_client,
            smtp_factory=smtp_factory,
            sleep_fn=sleep_fn,
        )
        scheduler = ExpeditionScheduler(
            session_factory=session_factory,
            http_client=client,
            settings=settings,
            scoring_worker=worker,
        )
        backup_worker = BackupWorker(
            database_url=resolved_db_url,
            settings=settings,
        )
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.http_client = client
        app.state.llm_http_client = llm_http_client
        app.state.notification_http_client = notification_http_client
        app.state.smtp_factory = smtp_factory
        app.state.sleep_fn = sleep_fn
        app.state.default_user_id = settings.default_user_id
        app.state.scoring_worker = worker
        app.state.scheduler = scheduler
        app.state.backup_worker = backup_worker

        if workers_enabled:
            backup_worker.start()
            worker.start()
            scheduler.start()
        try:
            yield
        finally:
            if workers_enabled:
                backup_worker.stop()
                scheduler.stop()
                worker.stop()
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
    application.include_router(scoring_queue_router)
    application.include_router(schedule_router)

    if resolved_static_dir is not None and resolved_static_dir.is_dir():
        static_root = resolved_static_dir.resolve()
        assets_dir = static_root / "assets"
        if assets_dir.is_dir():
            application.mount(
                "/assets", StaticFiles(directory=str(assets_dir)), name="static-assets"
            )

        @application.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            normalized = full_path.lstrip("/")
            if (
                normalized == "api"
                or any(normalized.startswith(prefix) for prefix in _RESERVED_API_PREFIXES)
            ):
                raise HTTPException(status_code=404, detail="Not Found")

            if normalized:
                candidate = (static_root / normalized).resolve()
                if candidate.is_relative_to(static_root) and candidate.is_file():
                    return FileResponse(candidate)

            index_file = static_root / "index.html"
            if index_file.is_file():
                return FileResponse(index_file)
            raise HTTPException(status_code=404, detail="Static SPA entrypoint not found")

    return application


app = create_app()
