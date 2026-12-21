"""Validated local SQLite snapshots with rolling retention."""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

SNAPSHOT_PREFIX = "outwall-"
SNAPSHOT_SUFFIX = ".db"
_SNAPSHOT_NAME_RE = re.compile(r"^outwall-(\d{8})-(\d{6})(?:-(\d+))?\.db$")


class BackupIntegrityError(RuntimeError):
    """Raised when a snapshot fails SQLite integrity validation."""


def sqlite_source_path(database_url: str) -> Path | None:
    """Return the file path for a file-backed SQLite URL, otherwise None."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return None
    db_path = url.database
    if not db_path or db_path == ":memory:" or db_path.startswith("file:"):
        return None
    return Path(db_path)


def _snapshot_timestamp(now: datetime | None) -> datetime:
    ref = now or datetime.now(UTC)
    if ref.tzinfo is None:
        return ref.replace(tzinfo=UTC)
    return ref.astimezone(UTC)


def snapshot_sort_key(path: Path) -> tuple[datetime, int, str] | None:
    """Parse worker snapshot names into a deterministic ordering key."""
    match = _SNAPSHOT_NAME_RE.match(path.name)
    if match is None:
        return None
    date_part, time_part, suffix_part = match.groups()
    try:
        stamp = datetime.strptime(f"{date_part}{time_part}", "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None
    return (stamp, int(suffix_part or 0), path.name)


def list_snapshots(backup_dir: Path) -> list[Path]:
    """Return worker-created snapshots ordered oldest to newest."""
    if not backup_dir.is_dir():
        return []
    found: list[tuple[tuple[datetime, int, str], Path]] = []
    for entry in backup_dir.iterdir():
        if not entry.is_file():
            continue
        key = snapshot_sort_key(entry)
        if key is not None:
            found.append((key, entry))
    found.sort(key=lambda item: item[0])
    return [path for _key, path in found]


def newest_snapshot(backup_dir: Path) -> Path | None:
    """Return the newest worker-created snapshot, if any."""
    snapshots = list_snapshots(backup_dir)
    return snapshots[-1] if snapshots else None


def _next_snapshot_path(backup_dir: Path, stamp: datetime) -> Path:
    base = f"{SNAPSHOT_PREFIX}{stamp.strftime('%Y%m%d-%H%M%S')}"
    candidate = backup_dir / f"{base}{SNAPSHOT_SUFFIX}"
    if not candidate.exists():
        return candidate
    counter = 1
    while True:
        candidate = backup_dir / f"{base}-{counter}{SNAPSHOT_SUFFIX}"
        if not candidate.exists():
            return candidate
        counter += 1


def _copy_sqlite_database(source_path: Path, temp_path: Path) -> None:
    """Copy a live SQLite database, including uncheckpointed WAL pages."""
    source_conn = sqlite3.connect(str(source_path), timeout=30)
    try:
        source_conn.execute("PRAGMA busy_timeout=30000")
        dest_conn = sqlite3.connect(str(temp_path), timeout=30)
        try:
            source_conn.backup(dest_conn)
            dest_conn.execute("PRAGMA journal_mode=DELETE")
            dest_conn.commit()
        finally:
            dest_conn.close()
    finally:
        source_conn.close()


def _verify_snapshot(temp_path: Path) -> None:
    conn = sqlite3.connect(str(temp_path), timeout=30)
    try:
        rows = conn.execute("PRAGMA integrity_check").fetchall()
    finally:
        conn.close()
    if rows != [("ok",)]:
        raise BackupIntegrityError(f"Snapshot integrity check failed: {rows!r}")


def create_snapshot(
    source_path: Path,
    backup_dir: Path,
    *,
    now: datetime | None = None,
) -> Path:
    """Create a validated, self-contained snapshot and publish it atomically."""
    if not source_path.is_file():
        raise FileNotFoundError(source_path)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = _snapshot_timestamp(now)
    final_path = _next_snapshot_path(backup_dir, stamp)
    fd, temp_name = tempfile.mkstemp(dir=backup_dir, prefix=f".{final_path.stem}.", suffix=".tmp")
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        # mkstemp creates 0600 files; snapshots must stay readable on bind mounts.
        temp_path.chmod(0o644)
        _copy_sqlite_database(source_path, temp_path)
        _verify_snapshot(temp_path)
        os.replace(temp_path, final_path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    return final_path


def prune_snapshots(backup_dir: Path, keep: int) -> list[Path]:
    """Delete oldest worker snapshots beyond keep; never touch other files."""
    limit = max(1, int(keep))
    snapshots = list_snapshots(backup_dir)
    stale = snapshots[:-limit] if len(snapshots) > limit else []
    removed: list[Path] = []
    for path in stale:
        try:
            path.unlink()
            removed.append(path)
        except FileNotFoundError:
            continue
        except OSError:
            logger.exception("Failed to delete old snapshot %s", path)
    return removed
