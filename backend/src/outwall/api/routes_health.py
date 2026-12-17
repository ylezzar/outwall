"""Health check endpoint."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from outwall.api.deps import get_current_user_id, get_db, get_scheduler, get_scoring_worker
from outwall.schemas import HealthResponse
from outwall.worker.runner import ScoringWorker
from outwall.worker.scheduler import ExpeditionScheduler

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
    worker: ScoringWorker | None = Depends(get_scoring_worker),
    scheduler: ExpeditionScheduler | None = Depends(get_scheduler),
) -> HealthResponse:
    """Check service liveness, database connectivity, and worker/scheduler status."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database unavailable: {exc}",
        ) from exc
    return HealthResponse(
        status="ok",
        database="connected",
        default_user_id=user_id,
        worker_status=worker.current_status() if worker is not None else "idle",
        scheduler_status=scheduler.current_status() if scheduler is not None else "idle",
    )
