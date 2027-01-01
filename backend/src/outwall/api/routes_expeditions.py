"""Expedition trigger and telemetry endpoints."""

from __future__ import annotations

from collections.abc import Callable

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.api.deps import (
    get_current_user_id,
    get_db,
    get_http_client,
    get_llm_http_client,
    get_scoring_worker,
    get_sleep_fn,
)
from outwall.config import get_settings
from outwall.connectors import PoliteHttpClient
from outwall.models import Expedition
from outwall.schemas import (
    ExpeditionCreateRequest,
    ExpeditionResponse,
    ExpeditionScoreRequest,
    ExpeditionScoreResponse,
    ExpeditionStats,
)
from outwall.scoring.base import ScorerConfigError
from outwall.scoring.providers import configured_fallback_targets
from outwall.services.dossier import get_dossier
from outwall.services.expedition import run_expedition
from outwall.services.scoring import score_expedition
from outwall.worker.queue import enqueue_jobs
from outwall.worker.runner import ScoringWorker

router = APIRouter(prefix="/api/v1/expeditions", tags=["expeditions"])


def _to_response(exp: Expedition) -> ExpeditionResponse:
    raw_stats = exp.stats_json or {}
    stats = ExpeditionStats(
        raw_fetched=int(raw_stats.get("raw_fetched", 0)),
        new_unseen=int(raw_stats.get("new_unseen", 0)),
        territory_matched=int(raw_stats.get("territory_matched", 0)),
        passed_pre_filter=int(raw_stats.get("passed_pre_filter", 0)),
        salary_rejected=int(raw_stats.get("salary_rejected", 0)),
        ready_for_flare=int(raw_stats.get("ready_for_flare", 0)),
        queued_for_scoring=int(raw_stats.get("queued_for_scoring", 0)),
        errors=dict(raw_stats.get("errors") or {}),
    )
    return ExpeditionResponse(
        id=exp.id,
        triggered_by_user_id=exp.triggered_by_user_id,
        started_at=exp.started_at,
        finished_at=exp.finished_at,
        status=exp.status,
        trigger_source=exp.trigger_source or "manual",
        company_ids=list(exp.company_ids_json or []),
        stats=stats,
        raw_fetched=stats.raw_fetched,
        new_unseen=stats.new_unseen,
        territory_matched=stats.territory_matched,
        passed_pre_filter=stats.passed_pre_filter,
        salary_rejected=stats.salary_rejected,
        ready_for_flare=stats.ready_for_flare,
        queued_for_scoring=stats.queued_for_scoring,
        errors=stats.errors,
        scoring=raw_stats.get("scoring"),
    )


@router.post("", response_model=ExpeditionResponse, status_code=status.HTTP_201_CREATED)
def trigger_expedition(
    payload: ExpeditionCreateRequest | None = None,
    db: Session = Depends(get_db),
    http_client: PoliteHttpClient = Depends(get_http_client),
    user_id: str = Depends(get_current_user_id),
    worker: ScoringWorker | None = Depends(get_scoring_worker),
) -> ExpeditionResponse:
    """Run ATS ingestion + Stage-2 filtering and auto-enqueue newly unseen ready jobs."""
    req = payload or ExpeditionCreateRequest()
    settings = get_settings()
    ready_for_flare_ids: list[str] = []
    try:
        exp = run_expedition(
            session=db,
            http_client=http_client,
            user_id=user_id,
            company_ids=req.company_ids,
            max_batch=req.max_batch,
            usd_to_cad=settings.usd_to_cad,
            max_workers=settings.detail_fetch_max_workers,
            trigger_source="manual",
            out_ready_for_flare_ids=ready_for_flare_ids,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    if (
        req.auto_score
        and ready_for_flare_ids
        and get_dossier(db, user_id) is not None
        and configured_fallback_targets(settings)
    ):
        queued = enqueue_jobs(
            db,
            user_id=user_id,
            job_ids=ready_for_flare_ids,
            expedition_id=exp.id,
            include_failed=False,
        )
        updated_stats = dict(exp.stats_json or {})
        updated_stats["queued_for_scoring"] = queued
        exp.stats_json = updated_stats
        db.commit()
        db.refresh(exp)
        if queued > 0 and worker is not None:
            worker.wake()

    return _to_response(exp)


@router.get("", response_model=list[ExpeditionResponse])
def list_expeditions(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[ExpeditionResponse]:
    """List recent expedition runs ordered newest first."""
    rows = list(
        db.scalars(
            select(Expedition).order_by(Expedition.started_at.desc()).limit(limit)
        ).all()
    )
    return [_to_response(exp) for exp in rows]


@router.get("/{expedition_id}", response_model=ExpeditionResponse)
def get_expedition(
    expedition_id: str,
    db: Session = Depends(get_db),
) -> ExpeditionResponse:
    """Fetch a single expedition record and its funnel telemetry."""
    exp = db.get(Expedition, expedition_id)
    if exp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Expedition '{expedition_id}' not found.",
        )
    return _to_response(exp)


@router.post("/{expedition_id}/score", response_model=ExpeditionScoreResponse)
def score_expedition_route(
    expedition_id: str,
    payload: ExpeditionScoreRequest | None = None,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
    llm_http_client: httpx.Client | None = Depends(get_llm_http_client),
    sleep_fn: Callable[[float], None] | None = Depends(get_sleep_fn),
) -> ExpeditionScoreResponse:
    """Score pending_flare jobs for an expedition in chunks or prepare manual_batch."""
    req = payload or ExpeditionScoreRequest()
    settings = get_settings()
    try:
        return score_expedition(
            db,
            expedition_id=expedition_id,
            user_id=user_id,
            settings=settings,
            provider=req.provider,
            model=req.model,
            chunk_size=req.chunk_size,
            max_jobs=req.max_jobs,
            job_ids=req.job_ids,
            http_client=llm_http_client,
            sleep_fn=sleep_fn,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (ValueError, ScorerConfigError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
