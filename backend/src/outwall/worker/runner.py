"""In-process background Flare scoring worker with RPM pacing, cooldown, and fallback."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from outwall.config import Settings
from outwall.models import ScoringQueueItem, ScoringWorkerState
from outwall.notifications.email import SmtpFactory
from outwall.notifications.service import dispatch_digest_for_user
from outwall.scoring.base import (
    ScorerConfigError,
    ScorerError,
    ScorerTransientError,
    ScorerValidationError,
    ScoringJobInput,
)
from outwall.scoring.providers import FallbackTarget, configured_fallback_targets, get_scorer
from outwall.services.dossier import get_dossier
from outwall.services.scoring import _dossier_to_scoring_input, _persist_evaluated_state
from outwall.worker.leases import acquire_or_renew_lease, release_lease
from outwall.worker.queue import (
    claim_next_chunk,
    get_or_create_worker_state,
    recover_stale_queue_items,
)

logger = logging.getLogger(__name__)

_LEASE_NAME = "scoring_worker"


def _ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


class ScoringWorker:
    """Single-flight DB-backed background scoring worker."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        owner_id: str | None = None,
        llm_http_client: httpx.Client | None = None,
        notification_http_client: httpx.Client | None = None,
        smtp_factory: SmtpFactory | None = None,
        clock_fn: Callable[[], datetime] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self.owner_id = owner_id or f"worker-{uuid4().hex[:12]}"
        self._llm_http_client = llm_http_client
        self._notification_http_client = notification_http_client
        self._smtp_factory = smtp_factory
        self._clock_fn = clock_fn or (lambda: datetime.now(UTC))
        self._sleep_fn = sleep_fn or time.sleep

        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_dispatch_at: datetime | None = None
        self._target_cooldowns: dict[tuple[str, str], datetime] = {}
        self._next_chunk_size_override: int | None = None

    def start(self) -> None:
        """Start background worker daemon thread if not already running."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name=f"outwall-{self.owner_id}",
            daemon=True,
        )
        self._thread.start()

    def stop(self, *, timeout_seconds: float = 5.0) -> None:
        """Signal worker thread to exit cleanly and release active DB lease."""
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_seconds)
        self._thread = None
        try:
            with self._session_factory() as session:
                release_lease(session, lease_name=_LEASE_NAME, owner_id=self.owner_id)
        except Exception:
            logger.exception("Failed to release scoring worker lease cleanly on stop")

    def wake(self) -> None:
        """Wake the background worker loop immediately."""
        self._wake_event.set()

    def current_status(self) -> str:
        """Return lightweight status string for health checks."""
        if self._stop_event.is_set():
            return "stopped"
        if self._thread is not None and self._thread.is_alive():
            return "running"
        return "idle"

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            wait_seconds = 5.0
            try:
                worked = self.run_once()
                if worked:
                    continue
                with self._session_factory() as session:
                    ws = session.get(ScoringWorkerState, self._settings.default_user_id)
                    cooldown_until = _ensure_aware(ws.cooldown_until) if ws else None
                    if cooldown_until is not None:
                        rem = (cooldown_until - self._clock_fn()).total_seconds()
                        if rem > 0:
                            wait_seconds = min(30.0, max(0.5, rem))
            except Exception:
                logger.exception("Unhandled error in background scoring worker loop")
                wait_seconds = 5.0

            self._wake_event.wait(timeout=wait_seconds)
            self._wake_event.clear()

    def _effective_min_interval(self) -> float:
        rpm_interval = (
            60.0 / float(self._settings.scoring_rpm)
            if self._settings.scoring_rpm > 0
            else 0.0
        )
        return max(float(self._settings.scoring_min_interval_seconds), rpm_interval)

    def _enforce_rpm_pacing(self) -> None:
        interval = self._effective_min_interval()
        if interval <= 0.0:
            self._last_dispatch_at = self._clock_fn()
            return
        if self._last_dispatch_at is not None:
            elapsed = (self._clock_fn() - self._last_dispatch_at).total_seconds()
            if elapsed < interval:
                self._sleep_fn(interval - elapsed)
        self._last_dispatch_at = self._clock_fn()

    def _select_available_target(
        self,
        *,
        targets: list[FallbackTarget],
        start_index: int,
        now: datetime,
    ) -> tuple[int, FallbackTarget] | None:
        if not targets:
            return None
        bounded_start = start_index % len(targets)
        for offset in range(len(targets)):
            idx = (bounded_start + offset) % len(targets)
            candidate = targets[idx]
            key = (candidate.provider, candidate.model)
            cd_until = self._target_cooldowns.get(key)
            if cd_until is None or cd_until <= now:
                self._target_cooldowns.pop(key, None)
                return idx, candidate
        return None

    def _next_user_with_work(self, session: Session, *, now: datetime) -> str | None:
        candidate_users = list(
            session.scalars(
                select(ScoringQueueItem.user_id)
                .where(
                    ScoringQueueItem.status == "queued",
                )
                .distinct()
            ).all()
        )
        for uid in candidate_users:
            ws = get_or_create_worker_state(session, uid)
            if ws.paused:
                if ws.status != "paused":
                    ws.status = "paused"
                    ws.updated_at = now
                    session.commit()
                continue
            cooldown = _ensure_aware(ws.cooldown_until)
            if cooldown is not None and cooldown > now:
                if ws.status != "cooling_down":
                    ws.status = "cooling_down"
                    ws.updated_at = now
                    session.commit()
                continue
            has_ready = session.scalar(
                select(ScoringQueueItem.id)
                .where(
                    ScoringQueueItem.user_id == uid,
                    ScoringQueueItem.status == "queued",
                    (ScoringQueueItem.next_attempt_at.is_(None))
                    | (ScoringQueueItem.next_attempt_at <= now),
                )
                .limit(1)
            )
            if has_ready is not None:
                return uid
        return None

    def run_once(
        self,
        *,
        user_id: str | None = None,
        now: datetime | None = None,
    ) -> bool:
        """Process a single eligible chunk from the queue; returns True if work ran."""
        ref = _ensure_aware(now) or self._clock_fn()

        with self._session_factory() as session:
            acquired = acquire_or_renew_lease(
                session,
                lease_name=_LEASE_NAME,
                owner_id=self.owner_id,
                ttl_seconds=self._settings.scoring_lease_ttl_seconds,
                now=ref,
            )
            if not acquired:
                return False

            recover_stale_queue_items(
                session,
                stale_ttl_seconds=self._settings.scoring_stale_item_ttl_seconds,
                now=ref,
            )

            target_user_id = user_id or self._next_user_with_work(session, now=ref)
            if target_user_id is None:
                return False

            ws = get_or_create_worker_state(session, target_user_id)
            if ws.paused:
                ws.status = "paused"
                ws.updated_at = ref
                session.commit()
                return False

            cooldown = _ensure_aware(ws.cooldown_until)
            if cooldown is not None:
                if cooldown > ref:
                    ws.status = "cooling_down"
                    ws.updated_at = ref
                    session.commit()
                    return False
                ws.cooldown_until = None
                ws.updated_at = ref
                session.commit()

            targets = configured_fallback_targets(self._settings)
            if not targets:
                ws.status = "error"
                ws.last_error = "No automated scoring provider with valid credentials configured."
                ws.updated_at = ref
                session.commit()
                return False

            selected = self._select_available_target(
                targets=targets,
                start_index=ws.fallback_index,
                now=ref,
            )
            if selected is None:
                earliest = min(self._target_cooldowns.values())
                ws.status = "cooling_down"
                ws.cooldown_until = earliest
                ws.updated_at = ref
                session.commit()
                return False

            target_idx, target = selected
            configured_chunk = max(1, min(25, self._settings.scoring_chunk_size))
            effective_chunk = (
                min(configured_chunk, self._next_chunk_size_override)
                if self._next_chunk_size_override is not None
                else configured_chunk
            )
            claimed = claim_next_chunk(
                session,
                user_id=target_user_id,
                owner_id=self.owner_id,
                chunk_size=effective_chunk,
                now=ref,
            )
            if not claimed:
                ws.status = "idle"
                ws.updated_at = ref
                session.commit()
                return False

            dossier = get_dossier(session, target_user_id)
            if dossier is None:
                for item, _j, _s, _t in claimed:
                    item.status = "failed"
                    item.locked_by = None
                    item.locked_at = None
                    item.last_error = (
                        "Candidate Dossier must be configured before automated scoring."
                    )
                    item.updated_at = ref
                ws.status = "error"
                ws.failed_in_run += len(claimed)
                ws.last_error = (
                    "Candidate Dossier must be configured before automated scoring."
                )
                ws.updated_at = ref
                session.commit()
                return True

            ws.status = "running"
            ws.active_provider = target.provider
            ws.active_model = target.model
            ws.fallback_index = target_idx
            ws.updated_at = ref
            session.commit()

            self._enforce_rpm_pacing()
            exec_now = _ensure_aware(now) or self._clock_fn()

            dossier_input, work_auth, guardrails = _dossier_to_scoring_input(dossier)
            chunk_inputs = [
                ScoringJobInput(
                    job_id=job.id,
                    company_id=job.company_id,
                    title=job.title,
                    location_raw=job.location_raw,
                    matched_territory=territory.slug if territory else None,
                    min_base_floor=territory.min_base_salary if territory else None,
                    floor_currency=territory.currency if territory else None,
                    salary_min=job.salary_min,
                    salary_max=job.salary_max,
                    salary_currency=job.salary_currency,
                    salary_status=state.salary_status,
                    pre_score=state.pre_score,
                    matched_keywords=list(state.matched_keywords_json or []),
                    description_text=job.description_text,
                )
                for _item, job, state, territory in claimed
            ]

            try:
                scorer = get_scorer(
                    target.provider,
                    self._settings,
                    http_client=self._llm_http_client,
                    model_override=target.model,
                )
                chunk_scores = scorer.score_chunk(chunk_inputs, dossier_input)
            except ScorerTransientError as exc:
                self._handle_transient_failure(
                    session,
                    ws=ws,
                    claimed=claimed,
                    targets=targets,
                    target_idx=target_idx,
                    target=target,
                    exc=exc,
                    now=exec_now,
                )
                return True
            except ScorerConfigError as exc:
                self._handle_config_failure(
                    session,
                    ws=ws,
                    claimed=claimed,
                    targets=targets,
                    target_idx=target_idx,
                    target=target,
                    exc=exc,
                    now=exec_now,
                )
                return True
            except ScorerValidationError as exc:
                self._handle_validation_failure(
                    session,
                    ws=ws,
                    user_id=target_user_id,
                    claimed=claimed,
                    work_auth=work_auth,
                    guardrails=guardrails,
                    provider_name=scorer.provider_name,
                    model_name=scorer.model_name,
                    exc=exc,
                    now=exec_now,
                    effective_yoe=dossier_input.effective_years_of_experience,
                    yoe_green_max_overage=dossier_input.yoe_green_max_overage,
                    yoe_amber_max_overage=dossier_input.yoe_amber_max_overage,
                    education=dossier_input.education,
                )
                return True
            except ScorerError as exc:
                for item, _j, _s, _t in claimed:
                    item.status = "failed"
                    item.attempts += 1
                    item.locked_by = None
                    item.locked_at = None
                    item.last_error = str(exc)
                    item.updated_at = exec_now
                ws.failed_in_run += len(claimed)
                ws.last_error = str(exc)
                ws.last_activity_at = exec_now
                ws.status = "idle"
                ws.updated_at = exec_now
                session.commit()
                return True

            self._next_chunk_size_override = None

            for item, job, state, territory in claimed:
                raw_output = chunk_scores[job.id]
                _persist_evaluated_state(
                    job=job,
                    state=state,
                    territory=territory,
                    raw_output=raw_output,
                    work_auth=work_auth,
                    guardrails=guardrails,
                    provider_name=scorer.provider_name,
                    model_name=scorer.model_name,
                    usd_to_cad=self._settings.usd_to_cad,
                    now=exec_now,
                    effective_yoe=dossier_input.effective_years_of_experience,
                    yoe_green_max_overage=dossier_input.yoe_green_max_overage,
                    yoe_amber_max_overage=dossier_input.yoe_amber_max_overage,
                    education=dossier_input.education,
                )
                item.status = "completed"
                item.attempts += 1
                item.locked_by = None
                item.locked_at = None
                item.next_attempt_at = None
                item.last_error = None
                item.updated_at = exec_now

            ws.completed_in_run += len(claimed)
            ws.consecutive_failures = 0
            ws.cooldown_until = None
            ws.last_error = None
            ws.last_activity_at = exec_now
            ws.updated_at = exec_now

            remaining = session.scalar(
                select(ScoringQueueItem.id)
                .where(
                    ScoringQueueItem.user_id == target_user_id,
                    ScoringQueueItem.status == "queued",
                )
                .limit(1)
            )
            ws.status = "paused" if ws.paused else ("running" if remaining else "idle")
            session.commit()

            try:
                dispatch_digest_for_user(
                    session,
                    user_id=target_user_id,
                    settings=self._settings,
                    http_client=self._notification_http_client,
                    smtp_factory=self._smtp_factory,
                    now=exec_now,
                )
            except Exception:
                logger.exception("Digest notification dispatch failed after scoring chunk")

            return True

    def _handle_transient_failure(
        self,
        session: Session,
        *,
        ws: ScoringWorkerState,
        claimed: list[tuple[ScoringQueueItem, object, object, object]],
        targets: list[FallbackTarget],
        target_idx: int,
        target: FallbackTarget,
        exc: ScorerTransientError,
        now: datetime,
    ) -> None:
        ws.consecutive_failures += 1
        ws.last_error = str(exc)
        ws.last_activity_at = now
        ws.updated_at = now

        should_fallback = (
            exc.is_quota_exhausted
            or ws.consecutive_failures >= max(1, self._settings.scoring_fallback_failure_threshold)
        )
        if should_fallback and len(targets) > 1:
            target_cd_secs = (
                self._settings.scoring_quota_cooldown_seconds
                if exc.is_quota_exhausted
                else (
                    exc.retry_after_seconds
                    if exc.retry_after_seconds is not None
                    else self._settings.scoring_default_cooldown_seconds
                )
            )
            self._target_cooldowns[(target.provider, target.model)] = now + timedelta(
                seconds=max(1.0, target_cd_secs)
            )
            next_selected = self._select_available_target(
                targets=targets,
                start_index=(target_idx + 1) % len(targets),
                now=now,
            )
            if next_selected is not None:
                next_idx, next_target = next_selected
                ws.fallback_index = next_idx
                ws.active_provider = next_target.provider
                ws.active_model = next_target.model
                ws.consecutive_failures = 0
                ws.cooldown_until = None
                ws.status = "running"
                for item, _j, _s, _t in claimed:
                    item.status = "queued"
                    item.attempts += 1
                    item.locked_by = None
                    item.locked_at = None
                    item.next_attempt_at = now
                    item.last_error = str(exc)
                    item.updated_at = now
                session.commit()
                return

            earliest_cd = min(self._target_cooldowns.values())
            ws.cooldown_until = earliest_cd
            ws.status = "cooling_down"
            for item, _j, _s, _t in claimed:
                item.status = "queued"
                item.attempts += 1
                item.locked_by = None
                item.locked_at = None
                item.next_attempt_at = earliest_cd
                item.last_error = str(exc)
                item.updated_at = now
            session.commit()
            return

        if exc.retry_after_seconds is not None:
            delay = max(1.0, exc.retry_after_seconds)
        elif exc.status_code in (429, 503):
            delay = max(1.0, self._settings.scoring_default_cooldown_seconds)
        else:
            max_attempts = max(item.attempts for item, _j, _s, _t in claimed)
            delay = min(
                300.0,
                max(1.0, self._settings.scoring_backoff_base_seconds * (2**max_attempts)),
            )

        cooldown_until = now + timedelta(seconds=delay)
        ws.cooldown_until = cooldown_until
        ws.status = "cooling_down"
        for item, _j, _s, _t in claimed:
            item.status = "queued"
            item.attempts += 1
            item.locked_by = None
            item.locked_at = None
            item.next_attempt_at = cooldown_until
            item.last_error = str(exc)
            item.updated_at = now
        session.commit()

    def _handle_config_failure(
        self,
        session: Session,
        *,
        ws: ScoringWorkerState,
        claimed: list[tuple[ScoringQueueItem, object, object, object]],
        targets: list[FallbackTarget],
        target_idx: int,
        target: FallbackTarget,
        exc: ScorerConfigError,
        now: datetime,
    ) -> None:
        self._target_cooldowns[(target.provider, target.model)] = now + timedelta(
            seconds=max(60.0, self._settings.scoring_quota_cooldown_seconds)
        )
        next_selected = self._select_available_target(
            targets=targets,
            start_index=(target_idx + 1) % len(targets),
            now=now,
        )
        if next_selected is not None:
            next_idx, next_target = next_selected
            ws.fallback_index = next_idx
            ws.active_provider = next_target.provider
            ws.active_model = next_target.model
            ws.consecutive_failures = 0
            ws.last_error = str(exc)
            ws.status = "running"
            ws.updated_at = now
            for item, _j, _s, _t in claimed:
                item.status = "queued"
                item.attempts += 1
                item.locked_by = None
                item.locked_at = None
                item.next_attempt_at = now
                item.last_error = str(exc)
                item.updated_at = now
            session.commit()
            return

        for item, _j, _s, _t in claimed:
            item.status = "failed"
            item.attempts += 1
            item.locked_by = None
            item.locked_at = None
            item.last_error = str(exc)
            item.updated_at = now
        ws.failed_in_run += len(claimed)
        ws.last_error = str(exc)
        ws.last_activity_at = now
        ws.status = "error"
        ws.updated_at = now
        session.commit()

    def _handle_validation_failure(
        self,
        session: Session,
        *,
        ws: ScoringWorkerState,
        user_id: str,
        claimed: list[tuple[ScoringQueueItem, Any, Any, Any]],
        work_auth: Any,
        guardrails: Any,
        provider_name: str,
        model_name: str,
        exc: ScorerValidationError,
        now: datetime,
        effective_yoe: int | None = None,
        yoe_green_max_overage: int = 2,
        yoe_amber_max_overage: int = 4,
        education: Any = None,
    ) -> None:
        """Salvage partial chunk scores and adaptively split remaining items for retry."""
        salvaged = 0
        unscored: list[ScoringQueueItem] = []

        for item, job, state, territory in claimed:
            raw_output = exc.partial_results.get(job.id)
            if raw_output is None:
                unscored.append(item)
                continue
            _persist_evaluated_state(
                job=job,
                state=state,
                territory=territory,
                raw_output=raw_output,
                work_auth=work_auth,
                guardrails=guardrails,
                provider_name=provider_name,
                model_name=model_name,
                usd_to_cad=self._settings.usd_to_cad,
                now=now,
                effective_yoe=effective_yoe,
                yoe_green_max_overage=yoe_green_max_overage,
                yoe_amber_max_overage=yoe_amber_max_overage,
                education=education,
            )
            item.status = "completed"
            item.attempts += 1
            item.locked_by = None
            item.locked_at = None
            item.next_attempt_at = None
            item.last_error = None
            item.updated_at = now
            ws.completed_in_run += 1
            salvaged += 1

        requeued = 0
        for item in unscored:
            next_attempts = item.attempts + 1
            item.attempts = next_attempts
            item.locked_by = None
            item.locked_at = None
            item.last_error = str(exc)
            item.updated_at = now
            if next_attempts < 3:
                item.status = "queued"
                if len(claimed) > 1:
                    item.next_attempt_at = now
                else:
                    delay = max(
                        0.0,
                        self._settings.scoring_backoff_base_seconds
                        * (2 ** (next_attempts - 1)),
                    )
                    item.next_attempt_at = (
                        now + timedelta(seconds=delay) if delay > 0 else now
                    )
                requeued += 1
            else:
                item.status = "failed"
                item.next_attempt_at = None
                ws.failed_in_run += 1

        if requeued > 0 and len(claimed) > 1:
            self._next_chunk_size_override = (
                1 if len(unscored) == 1 else max(1, len(unscored) // 2)
            )
        else:
            self._next_chunk_size_override = None

        ws.last_error = str(exc)
        ws.last_activity_at = now
        ws.updated_at = now
        remaining = session.scalar(
            select(ScoringQueueItem.id)
            .where(
                ScoringQueueItem.user_id == user_id,
                ScoringQueueItem.status == "queued",
            )
            .limit(1)
        )
        ws.status = "paused" if ws.paused else ("running" if remaining else "idle")
        session.commit()

        if salvaged > 0:
            try:
                dispatch_digest_for_user(
                    session,
                    user_id=user_id,
                    settings=self._settings,
                    http_client=self._notification_http_client,
                    smtp_factory=self._smtp_factory,
                    now=now,
                )
            except Exception:
                logger.exception("Digest notification dispatch failed after partial salvage")
