"""In-process periodic backup worker for local SQLite snapshots."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from outwall.config import Settings
from outwall.services.backup import (
    create_snapshot,
    newest_snapshot,
    prune_snapshots,
    snapshot_sort_key,
    sqlite_source_path,
)

logger = logging.getLogger(__name__)


class BackupWorker:
    """Daemon worker that takes validated local SQLite snapshots on an interval."""

    def __init__(
        self,
        *,
        database_url: str,
        settings: Settings,
        clock_fn: Callable[[], datetime] | None = None,
        owner_id: str | None = None,
    ) -> None:
        self._database_url = database_url
        self._settings = settings
        self._clock_fn = clock_fn or (lambda: datetime.now(UTC))
        self.owner_id = owner_id or f"backup-{uuid4().hex[:12]}"

        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._tick_lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the backup daemon thread if not already running."""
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
        """Signal the backup thread to exit cleanly."""
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_seconds)
        self._thread = None

    def wake(self) -> None:
        """Wake the backup thread to check whether a snapshot is due."""
        self._wake_event.set()

    def current_status(self) -> str:
        """Return lightweight worker status."""
        if self._stop_event.is_set():
            return "stopped"
        if self._thread is not None and self._thread.is_alive():
            return "running"
        return "idle"

    def _loop(self) -> None:
        poll_interval = max(1.0, float(self._settings.backup_poll_seconds))
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception:
                logger.exception("Unhandled error in backup worker loop")
            self._wake_event.wait(timeout=poll_interval)
            self._wake_event.clear()

    def _is_due(self, now: datetime, backup_dir: Path) -> bool:
        newest = newest_snapshot(backup_dir)
        if newest is None:
            return True
        key = snapshot_sort_key(newest)
        if key is None:
            return True
        interval = timedelta(hours=float(self._settings.backup_interval_hours))
        return now - key[0] >= interval

    def tick(self, *, now: datetime | None = None) -> Path | None:
        """Create a snapshot when due; return its path or None when skipped."""
        if not self._settings.backup_enabled:
            return None
        source_path = sqlite_source_path(self._database_url)
        if source_path is None:
            logger.debug("Skipping backup for non-file SQLite database URL")
            return None
        if not source_path.is_file():
            logger.debug(
                "Skipping backup; SQLite database file does not exist: %s", source_path
            )
            return None
        if not self._tick_lock.acquire(blocking=False):
            return None
        try:
            ref = now or self._clock_fn()
            if ref.tzinfo is None:
                ref = ref.replace(tzinfo=UTC)
            backup_dir = self._settings.backup_dir
            if not self._is_due(ref, backup_dir):
                return None
            try:
                snapshot = create_snapshot(source_path, backup_dir, now=ref)
            except Exception:
                logger.exception("Database snapshot failed")
                return None
            removed = prune_snapshots(backup_dir, self._settings.backup_keep)
            logger.info(
                "Created database snapshot %s (pruned %d old snapshot(s))",
                snapshot,
                len(removed),
            )
            return snapshot
        finally:
            self._tick_lock.release()
