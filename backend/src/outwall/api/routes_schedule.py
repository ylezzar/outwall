"""Recurring schedule configuration and test notification endpoints."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from outwall.api.deps import (
    get_current_user_id,
    get_db,
    get_notification_http_client,
    get_scheduler,
    get_smtp_factory,
)
from outwall.config import get_settings
from outwall.notifications.service import send_test_notification
from outwall.schemas import (
    ScheduleResponse,
    ScheduleUpdateRequest,
    TestNotificationResponse,
)
from outwall.services.schedule import (
    get_or_create_schedule,
    schedule_to_response,
    update_user_schedule,
)
from outwall.worker.scheduler import ExpeditionScheduler

router = APIRouter(prefix="/api/v1", tags=["schedule"])


@router.get("/schedule", response_model=ScheduleResponse)
def read_schedule(
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
) -> ScheduleResponse:
    """Return the user's recurring expedition schedule and non-secret channel flags."""
    settings = get_settings()
    schedule = get_or_create_schedule(db, user_id)
    return schedule_to_response(
        schedule,
        settings,
        lock_ttl_seconds=settings.schedule_lock_ttl_seconds,
    )


@router.put("/schedule", response_model=ScheduleResponse)
def put_schedule(
    payload: ScheduleUpdateRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
    scheduler: ExpeditionScheduler | None = Depends(get_scheduler),
) -> ScheduleResponse:
    """Validate and update the user's recurring cron + IANA timezone schedule."""
    settings = get_settings()
    try:
        updated = update_user_schedule(
            db,
            user_id=user_id,
            payload=payload,
            settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    if scheduler is not None:
        scheduler.wake()
    return updated


@router.post("/notifications/test", response_model=TestNotificationResponse)
def trigger_test_notification(
    http_client: httpx.Client | None = Depends(get_notification_http_client),
    smtp_factory: Callable[..., Any] | None = Depends(get_smtp_factory),
) -> TestNotificationResponse:
    """Send a synthetic test alert to all configured .env notification channels."""
    settings = get_settings()
    return send_test_notification(
        settings,
        http_client=http_client,
        smtp_factory=smtp_factory,
    )
