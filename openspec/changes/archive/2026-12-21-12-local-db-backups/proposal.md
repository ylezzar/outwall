# Proposal

## Why

Outwall's SQLite database holds the user's Dossier, job pipeline, scoring history, schedules, and tailored resume records. There is no automatic backup today: `data/backups/` only has manually copied files, and a plain file copy during WAL mode can be stale or corrupt. The user wants periodic, validated snapshots that can go to a chosen folder, including an iCloud Drive synced folder, so backups can leave the machine through the operating system's file sync without adding an app-managed cloud upload service to Outwall.

## What Changes

Add **12-local-db-backups** — periodic local SQLite snapshots built into the backend, with a configurable backup directory that can point to any writable folder, including an iCloud Drive synced folder. A small background worker takes safe online snapshots on a timer, verifies them, keeps a rolling set of recent files, and stops cleanly with the other workers. No schema migration and no API contract change.

**In Scope:**
- **Backup engine (`backend/src/outwall/services/backup.py`):** Create a consistent SQLite snapshot with Python's `sqlite3.Connection.backup()` so committed writes in `-wal` are included. Write to a temp file in the backup directory, switch the snapshot to single-file journal mode, verify `PRAGMA integrity_check` returns `ok`, then atomically rename to `outwall-YYYYMMDD-HHMMSS.db` (UTC, with a numeric suffix on name collision).
- **Retention:** After a successful snapshot, keep only the newest `OUTWALL_BACKUP_KEEP` worker snapshot files and delete older ones. Never delete files that do not match the worker naming pattern, such as the existing manual `outwall-docker-*.db` and `outwall-local-*.db` backups.
- **Failure safety:** On any copy, integrity, or rename error, remove the temp file, keep existing snapshots, and log the error without stopping the background loop. Skip missing source files, in-memory SQLite URLs, and non-SQLite URLs without creating an empty backup.
- **Backup worker (`backend/src/outwall/worker/backup.py`):** A daemon thread that checks on startup and every poll interval. It skips a run when the newest matching snapshot is newer than the configured interval, so restarts within the window do not create duplicates. Non-overlapping ticks only.
- **Settings (`backend/src/outwall/config.py`):** Add `backup_enabled` (default `true`), `backup_dir` (default `data/backups`), `backup_interval_hours` (default `24`), `backup_keep` (default `7`), and `backup_poll_seconds` (default `60`). Validate `keep >= 1`, `interval > 0`, and `poll > 0`. Expand a leading `~` in `backup_dir` and accept paths containing spaces.
- **Configurable backup path for iCloud Drive or any host folder:** `OUTWALL_BACKUP_DIR` is the single path setting. Outside Docker it is the folder where the app writes snapshots, including a local or iCloud Drive synced folder. In Docker Compose it is the host folder mounted at `/app/backups` (default `./data/backups`), while the container keeps `OUTWALL_BACKUP_DIR=/app/backups`. An operator can set an absolute path such as `/Users/<name>/Library/Mobile Documents/com~apple~CloudDocs/Outwall Backups` in `.env`; snapshots are written there and iCloud Drive syncs them. Restore steps read from `/app/backups` so they use the configured host folder.
- **App lifecycle (`backend/src/outwall/main.py`):** Create the backup worker, expose it on `app.state.backup_worker`, start and stop it with the other background workers when `OUTWALL_WORKERS_ENABLED` is on.
- **Self-hosted deployment:** `docker-compose.yml` mounts the configurable host backup folder at `/app/backups` and sets `OUTWALL_BACKUP_DIR=/app/backups` so snapshots survive container or volume loss. `Dockerfile` and `.env.example` document the defaults. `README.md` documents settings, default and iCloud Drive path examples, Docker file-access notes, and restore steps that work with the configured folder.
- **Offline verification & CI coverage:** `backend/tests/test_backup.py` covers WAL-inclusive snapshots, integrity, interval/restart behavior, retention isolation, failure cleanup, no-op cases, settings bounds, home-relative path expansion, backup directories with spaces, worker error isolation, and app lifespan start/stop. Tests run under `pytest -v backend/tests` in `make check` and `.github/workflows/ci.yml`. No live network calls.

**Out of Scope:**
- App-managed cloud upload or sync (S3, restic, rclone, rsync, CloudKit, iCloud Drive APIs), automatic discovery of the iCloud folder, encryption at rest, or cloud sync conflict handling. Syncing a user-selected folder is left to the operating system.
- PostgreSQL backups (`pg_dump`); the worker is a no-op for non-SQLite URLs.
- Backup browser UI, REST download/restore endpoints, or Web/Apple changes.
- Automatic backup of `data/resumes/`, local header JSON, `.env`, or other non-database files.
- Automatic restore or restore verification against the app; README gives manual steps.

## Capabilities

### New Capabilities
- `local-database-backups`: Periodic, validated local SQLite snapshots with retention, failure isolation, background worker lifecycle, and user-selected backup directory paths including iCloud Drive synced folders.

### Modified Capabilities
- `self-hosted-deployment`: Docker Compose persists local database snapshots on a configurable host-mounted backup directory outside the database volume, with documented settings, iCloud Drive host path support, and restore steps.

## Impact

- **Backend:** `backend/src/outwall/config.py`, `backend/src/outwall/services/backup.py` (new), `backend/src/outwall/worker/backup.py` (new), `backend/src/outwall/main.py`.
- **Deployment & Docs:** `Dockerfile`, `docker-compose.yml`, `.env.example`, `README.md`.
- **Tests:** `backend/tests/test_backup.py` (new/extended), `backend/tests/conftest.py` (isolate backup dir in tests).
- **Database:** No model or Alembic migration changes. Snapshots contain full copies of existing tables, including shared ingestion and user-scoped tables.
- **Repository Safety:** Snapshot files remain under ignored `data/` by default, and a user-selected iCloud path stays outside the repository. They are never committed.
