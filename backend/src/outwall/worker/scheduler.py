"""Recurring expedition scheduler with newly-unseen-only enqueue and overlap guard."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from outwall.config import Settings
from outwall.connectors import PoliteHttpClient
from outwall.models import Expedition, UserSchedule
from outwall.scoring.providers import configured_fallback_targets
from outwall.services.dossier import get_dossier
from outwall.services.expedition import run_expedition
from outwall.services.schedule import compute_next_run_at
from outwall.worker.queue import enqueue_jobs
from outwall.worker.runner import ScoringWorker

logger = logging.getLogger(__name__)


def _ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


class ExpeditionScheduler:
    """In-process recurring cron/IANA scheduler with strict overlap protection."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        http_client: PoliteHttpClient,
        settings: Settings,
        scoring_worker: ScoringWorker | None = None,
        owner_id: str | None = None,
        clock_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._http_client = http_client
        self._settings = settings
        self._scoring_worker = scoring_worker
        self.owner_id = owner_id or f"sched-{uuid4().hex[:12]}"
        self._clock_fn = clock_fn or (lambda: datetime.now(UTC))

        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Recover stale locks and start background scheduler daemon thread."""
        self.recover_stale_locks()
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
        """Signal scheduler thread to exit cleanly."""
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_seconds)
        self._thread = None

    def wake(self) -> None:
        """Wake the scheduler thread to inspect updated schedules."""
        self._wake_event.set()

    def current_status(self) -> str:
        """Return lightweight scheduler status for health checks."""
        if self._stop_event.is_set():
            return "stopped"
        if self._thread is not None and self._thread.is_alive():
            return "running"
        return "idle"

    def _loop(self) -> None:
        poll_interval = max(1.0, float(self._settings.scheduler_poll_seconds))
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception:
                logger.exception("Unhandled error in expedition scheduler loop")
            self._wake_event.wait(timeout=poll_interval)
            self._wake_event.clear()

    def recover_stale_locks(self, *, now: datetime | None = None) -> int:
        """Clear expired schedule locks and mark orphaned running scheduled runs failed."""
        ref = _ensure_aware(now) or self._clock_fn()
        cutoff = ref - timedelta(seconds=max(1, self._settings.schedule_lock_ttl_seconds))

        with self._session_factory() as session:
            sched_res = session.execute(
                update(UserSchedule)
                .where(
                    UserSchedule.running_lock_owner.is_not(None),
                    or_(
                        UserSchedule.running_lock_acquired_at.is_(None),
                        UserSchedule.running_lock_acquired_at < cutoff,
                    ),
                )
                .values(
                    running_lock_owner=None,
                    running_lock_acquired_at=None,
                    last_status="failed",
                    last_error="Recovered stale schedule lock after restart",
                    updated_at=ref,
                )
                .execution_options(synchronize_session=False)
            )
            session.execute(
                update(Expedition)
                .where(
                    Expedition.trigger_source == "scheduled",
                    Expedition.status == "running",
                    Expedition.started_at < cutoff,
                )
                .values(status="failed", finished_at=ref)
                .execution_options(synchronize_session=False)
            )
            session.commit()
            session.expire_all()
            return int(sched_res.rowcount or 0)

    def tick(self, *, now: datetime | None = None) -> int:
        """Check due enabled schedules, execute with overlap guard, and advance next_run_at."""
        ref = _ensure_aware(now) or self._clock_fn()
        lock_cutoff = ref - timedelta(
            seconds=max(1, self._settings.schedule_lock_ttl_seconds)
        )
        executed = 0

        with self._session_factory() as session:
            schedules = list(
                session.scalars(
                    select(UserSchedule).where(UserSchedule.enabled.is_(True))
                ).all()
            )
            due_ids: list[str] = []
            for sched in schedules:
                next_run = _ensure_aware(sched.next_run_at)
                if next_run is None:
                    sched.next_run_at = compute_next_run_at(
                        sched.cron_expression, sched.timezone, after=ref
                    )
                    sched.updated_at = ref
                    session.commit()
                    continue
                if next_run <= ref:
                    due_ids.append(sched.id)

        for schedule_id in due_ids:
            with self._session_factory() as session:
                sched = session.get(UserSchedule, schedule_id)
                if sched is None or not sched.enabled:
                    continue

                lock_res = session.execute(
                    update(UserSchedule)
                    .where(
                        UserSchedule.id == schedule_id,
                        or_(
                            UserSchedule.running_lock_owner.is_(None),
                            UserSchedule.running_lock_acquired_at < lock_cutoff,
                        ),
                    )
                    .values(
                        running_lock_owner=self.owner_id,
                        running_lock_acquired_at=ref,
                        updated_at=ref,
                    )
                    .execution_options(synchronize_session=False)
                )
                session.commit()
                session.expire_all()

                if int(lock_res.rowcount or 0) == 0:
                    sched = session.get(UserSchedule, schedule_id)
                    if sched is not None:
                        sched.last_status = "skipped_overlap"
                        sched.next_run_at = compute_next_run_at(
                            sched.cron_expression, sched.timezone, after=ref
                        )
                        sched.updated_at = ref
                        session.commit()
                    continue

                try:
                    sched = session.get(UserSchedule, schedule_id)
                    if sched is None:
                        continue
                    newly_ready: list[str] = []
                    exp = run_expedition(
                        session,
                        self._http_client,
                        user_id=sched.user_id,
                        company_ids=sched.company_ids_json,
                        max_batch=sched.max_batch,
                        usd_to_cad=self._settings.usd_to_cad,
                        max_workers=self._settings.detail_fetch_max_workers,
                        trigger_source="scheduled",
                        out_newly_ready_ids=newly_ready,
                    )
                    queued_count = 0
                    if (
                        sched.auto_score
                        and newly_ready
                        and get_dossier(session, sched.user_id) is not None
                        and configured_fallback_targets(self._settings)
                    ):
                        queued_count = enqueue_jobs(
                            session,
                            user_id=sched.user_id,
                            job_ids=newly_ready,
                            expedition_id=exp.id,
                            now=ref,
                            include_failed=False,
                        )
                        updated_stats = dict(exp.stats_json or {})
                        updated_stats["queued_for_scoring"] = queued_count
                        exp.stats_json = updated_stats

                    sched.last_run_at = ref
                    sched.last_expedition_id = exp.id
                    sched.last_status = "completed"
                    sched.last_error = None
                    session.commit()
                    executed += 1

                    if queued_count > 0 and self._scoring_worker is not None:
                        self._scoring_worker.wake()
                except Exception as exc:
                    session.rollback()
                    sched = session.get(UserSchedule, schedule_id)
                    if sched is not None:
                        sched.last_run_at = ref
                        sched.last_status = "failed"
                        sched.last_error = str(exc)
                        session.commit()
                finally:
                    session.expire_all()
                    sched = session.get(UserSchedule, schedule_id)
                    if sched is not None:
                        finish_ref = ref if now is not None else self._clock_fn()
                        sched.running_lock_owner = None
                        sched.running_lock_acquired_at = None
                        sched.next_run_at = (
                            compute_next_run_at(
                                sched.cron_expression, sched.timezone, after=finish_ref
                            )
                            if sched.enabled
                            else None
                        )
                        sched.updated_at = finish_ref
                        session.commit()

        return executed
