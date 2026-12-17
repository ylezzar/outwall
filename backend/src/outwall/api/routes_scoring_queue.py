"""Background scoring queue control and backlog drain endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from outwall.api.deps import get_current_user_id, get_db, get_scoring_worker
from outwall.config import get_settings
from outwall.schemas import (
    ScoreAllResponse,
    ScoringQueueResumeRequest,
    ScoringQueueRetryResponse,
    ScoringQueueStatusResponse,
)
from outwall.scoring.providers import configured_fallback_targets
from outwall.services.dossier import get_dossier
from outwall.worker.queue import (
    enqueue_all_pending,
    get_queue_status,
    pause_worker,
    resume_worker,
    retry_failed_items,
)
from outwall.worker.runner import ScoringWorker

router = APIRouter(prefix="/api/v1/scoring", tags=["scoring"])


@router.post(
    "/score-all",
    response_model=ScoreAllResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def score_all_pending(
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
    worker: ScoringWorker | None = Depends(get_scoring_worker),
) -> ScoreAllResponse:
    """Non-blocking endpoint that enqueues all pending_flare jobs for background scoring."""
    settings = get_settings()
    if get_dossier(db, user_id) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Candidate Dossier must be configured before running automated Flare scoring."
            ),
        )
    if not configured_fallback_targets(settings):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "No automated scoring provider with valid credentials is configured "
                "(currently manual_batch or missing API key)."
            ),
        )

    enqueued = enqueue_all_pending(db, user_id=user_id)
    queue_status = get_queue_status(db, user_id=user_id, settings=settings)
    if worker is not None:
        worker.wake()

    return ScoreAllResponse(
        status="accepted",
        enqueued_count=enqueued,
        total_pending_backlog=queue_status.pending_flare_backlog,
        queue=queue_status,
    )


@router.get("/queue", response_model=ScoringQueueStatusResponse)
def read_scoring_queue(
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> ScoringQueueStatusResponse:
    """Return live background scoring queue counts, cooldown, and fallback chain status."""
    settings = get_settings()
    return get_queue_status(db, user_id=user_id, settings=settings)


@router.post("/queue/pause", response_model=ScoringQueueStatusResponse)
def pause_scoring_queue(
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> ScoringQueueStatusResponse:
    """Pause the user's background scoring worker without dropping queued jobs."""
    settings = get_settings()
    pause_worker(db, user_id=user_id)
    return get_queue_status(db, user_id=user_id, settings=settings)


@router.post("/queue/resume", response_model=ScoringQueueStatusResponse)
def resume_scoring_queue(
    payload: ScoringQueueResumeRequest | None = None,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
    worker: ScoringWorker | None = Depends(get_scoring_worker),
) -> ScoringQueueStatusResponse:
    """Resume the user's background scoring worker and optionally clear cooldown."""
    settings = get_settings()
    req = payload or ScoringQueueResumeRequest()
    resume_worker(db, user_id=user_id, reset_cooldown=req.reset_cooldown)
    if worker is not None:
        worker.wake()
    return get_queue_status(db, user_id=user_id, settings=settings)


@router.post("/queue/retry-failed", response_model=ScoringQueueRetryResponse)
def retry_failed_scoring_queue(
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
    worker: ScoringWorker | None = Depends(get_scoring_worker),
) -> ScoringQueueRetryResponse:
    """Re-queue failed scoring items whose jobs are still pending_flare."""
    settings = get_settings()
    retried = retry_failed_items(db, user_id=user_id)
    if retried > 0 and worker is not None:
        worker.wake()
    queue_status = get_queue_status(db, user_id=user_id, settings=settings)
    return ScoringQueueRetryResponse(retried_count=retried, queue=queue_status)
