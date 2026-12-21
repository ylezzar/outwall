# Design

## Context

Outwall runs as a single-worker FastAPI app (`uvicorn --workers 1`) with an in-process scoring worker and expedition scheduler started from `main.py` lifespan. SQLite is the default database (`sqlite+pysqlite:///./data/outwall.db`) and uses WAL mode with `synchronous=NORMAL` (`database.py`). In Docker Compose the live DB sits in the named volume `outwall_outwall_data` at `/app/data/outwall.db`. The host `data/backups/` folder already holds manually copied files (`outwall-docker-*.db`, `outwall-local-*.db`), which are not managed by the app.

A plain copy of `outwall.db` during WAL mode can miss committed transactions still in `outwall.db-wal`. Python 3.12 includes `sqlite3.Connection.backup()`, which reads a consistent snapshot of the live database including WAL content without stopping writers.

The user also wants to put snapshots in an iCloud Drive synced folder. That is a user-selected local folder path, not an app-managed iCloud integration. macOS iCloud Drive normally lives under `~/Library/Mobile Documents/com~apple~CloudDocs/`, which contains spaces and is synced by the operating system.

## Goals / Non-Goals

**Goals:**
- Take safe, validated, atomic local SQLite snapshots on a fixed interval.
- Keep a rolling number of recent snapshots and never delete manual or unrelated files.
- Recover cleanly from failures without stopping the app or leaving partial files.
- Allow any writable backup folder, including a path with spaces and an iCloud Drive synced folder.
- Work on macOS local dev and Linux/macOS Docker deploys with a host-writable backup folder.
- Keep the feature dependency-free (standard library `sqlite3`).

**Non-Goals:**
- App-managed cloud upload, encryption, or cloud APIs (S3, restic, rclone, rsync, CloudKit, iCloud Drive APIs).
- Automatic discovery of an iCloud folder or cloud conflict handling; the operator provides the path and the OS syncs it.
- PostgreSQL backup support (the worker returns early for non-SQLite URLs).
- Backing up resumes, `.env`, or local header files (documented as a manual copy step).
- API endpoints, Web UI, Apple UI, or OpenAPI changes.
- Database schema changes (`dossiers`, `jobs`, etc. are unchanged; backups copy the whole DB).

## Decisions

### 1. Data Scope & Schema Boundary

- **No new tables or columns and no Alembic migration.** Backups copy the entire SQLite file, so all shared ingestion tables (`companies`, `jobs`, `expeditions`) and user-scoped tables (`users`, `territories`, `dossiers`, `user_job_state`, `applications`, `user_schedules`, `tailored_resumes`, etc.) are captured together and stay consistent by SQLite's page snapshot.
- **No user scoping:** Local backups are single-deployment server assets, not per-user API resources, and are never exposed through the API.

### 2. Snapshot Algorithm

New module `backend/src/outwall/services/backup.py`:

- `sqlite_source_path(database_url) -> Path | None`: parse with SQLAlchemy `make_url`. Return `None` for non-SQLite backends, missing database, `:memory:`, or URI memory forms; otherwise `Path(url.database)`.
- `create_snapshot(source_path, backup_dir, *, now=None) -> Path`:
  1. Confirm `source_path.is_file()`; otherwise raise `FileNotFoundError` (the worker checks first and skips).
  2. Create `backup_dir` and choose final name `outwall-<UTC YYYYMMDD-HHMMSS>.db`; if that name exists, append `-1`, `-2`, and so on. Use a unique hidden temp file (`.<stamp>...tmp`) in the same directory.
  3. Open the source with `sqlite3.connect(str(source_path), timeout=30)` (a normal reader; set `busy_timeout`) and copy all pages with `source_conn.backup(dest_conn)` into the temp DB. This includes WAL pages and yields a transactionally consistent copy while the app keeps writing.
  4. On the temp DB, run `PRAGMA journal_mode=DELETE` so the snapshot is a single self-contained file with no `-wal`/`-shm` siblings.
  5. Run `PRAGMA integrity_check` on the temp DB and require a single `"ok"` row; otherwise raise `BackupIntegrityError`.
  6. Close connections, set `0644` permissions (so host sync processes can read the file), then `os.replace(temp_path, final_path)` for atomic publication.
  7. On any exception, unlink the temp file if present and re-raise. Existing snapshots and unrelated files are never touched.
- Internal helpers `_copy_sqlite_database(source_path, temp_path)` and `_verify_snapshot(temp_path)` keep the copy and validation steps separately testable with monkeypatch.

### 3. Naming, Ordering & Retention

- Worker snapshot regex: `^outwall-\d{8}-\d{6}(?:-\d+)?\.db$`. Manual backups like `outwall-docker-2026-12-17.db` and `outwall-local-2026-12-16.db` do not match and are preserved.
- Order snapshots by parsed `(timestamp, suffix)` from the file name, then prune oldest while count exceeds `backup_keep`.
- `newest_snapshot(backup_dir)` parses the same pattern and converts the timestamp to UTC. A tick is due when no matching file exists or `now - newest_timestamp >= interval`. Filename time is used instead of mtime so restarts and copies behave predictably.

### 4. Background Worker Lifecycle

New module `backend/src/outwall/worker/backup.py`:

- `BackupWorker(database_url, settings, clock_fn=None)` mirrors `ExpeditionScheduler`: `start()`, `stop(timeout_seconds=5.0)`, `current_status()`, daemon thread named `outwall-backup-...`, `stop_event`, `poll_event`.
- `_loop()` calls `tick()` immediately, then waits `max(1.0, backup_poll_seconds)` on the wake event. Unhandled errors are logged and the loop continues.
- `tick(now=None) -> Path | None`:
  - Return `None` when `backup_enabled` is false or database URL is not file SQLite.
  - Return `None` when the source file is missing (debug log).
  - Use a non-blocking `threading.Lock`; if another tick holds it, return `None`.
  - Return `None` when the newest snapshot is younger than the interval.
  - Otherwise call `create_snapshot`, then prune old snapshots, log the created file, and return its path. Catch and log unexpected exceptions so the thread survives.
- `main.py` constructs the worker in lifespan and stores it on `app.state.backup_worker`. When `workers_enabled` is true, it starts alongside worker/scheduler and stops (before/after via `finally`) on shutdown.
- `tests/conftest.py` adds an autouse fixture pointing `OUTWALL_BACKUP_DIR` at `tmp_path / "backups"` so tests never write into the repo `data/backups`.

### 5. Configuration

Add to `Settings` (`backend/src/outwall/config.py`):

| Setting | Default | Validation |
| --- | --- | --- |
| `backup_enabled` | `True` | bool |
| `backup_dir` | `Path("data/backups")` | path; expand a leading `~` with `Path.expanduser()` on load |
| `backup_interval_hours` | `24.0` | `> 0` (uses `Field(gt=0)`) |
| `backup_keep` | `7` | `>= 1` (uses `Field(ge=1)`) |
| `backup_poll_seconds` | `60.0` | `> 0` (uses `Field(gt=0)`) |

Settings resolve from `.env`/environment via `OUTWALL_` prefix (for example `OUTWALL_BACKUP_DIR`). Paths with spaces are kept as one `Path`; no shell-style word splitting happens. A `field_validator` on `backup_dir` expands `~` for local runs, so `~/Library/Mobile Documents/com~apple~CloudDocs/Outwall Backups` resolves to the user's home folder.

### 6. Docker Compose, Dockerfile & Documentation

- `docker-compose.yml`: keep `OUTWALL_BACKUP_DIR: /app/backups` under `environment`. Change the backup bind mount host source to `${OUTWALL_BACKUP_DIR:-./data/backups}` at target `/app/backups`. Use bind long syntax (or a properly quoted scalar) so an absolute path containing spaces stays one source path. Compose reads `.env` for interpolation; `environment` overrides `env_file` inside the container, so the app still writes to `/app/backups`. The DB stays on the `outwall_data` named volume to keep SQLite WAL safe; only completed snapshot files cross the bind mount.
- `Dockerfile`: keep `OUTWALL_BACKUP_DIR=/app/backups` in ENV and `mkdir -p /app/data /app/backups`.
- `.env.example`: document the five backup settings and explain that `OUTWALL_BACKUP_DIR` is the snapshot directory for local runs and the host backup folder mounted at `/app/backups` in Docker. Show the default `./data/backups` and an iCloud Drive absolute-path example.
- `README.md`: document the settings table, default host folder, custom/iCloud Drive folder setup (absolute path in `.env`, create the folder first, grant the Docker runtime access to iCloud Drive if macOS blocks it), `~` expansion for local runs only, iCloud sync caveats, retention behavior in a synced folder, and restore steps.
- Restore steps use the backup mount from the service itself: `docker-compose run --rm --no-deps --entrypoint sh outwall -c '... cp /app/backups/outwall-YYYYMMDD-HHMMSS.db /app/data/outwall.db'`. This automatically uses the configured host folder (default or iCloud) without a hard-coded `$PWD/data/backups` mount.

### 7. User-Selected and iCloud Drive Backup Paths

- **One setting, two meanings by mode:** Outside Docker, `OUTWALL_BACKUP_DIR` is the directory where snapshots are written. In Docker Compose, it is the host directory bind-mounted to `/app/backups`; the container setting remains `/app/backups`. The default stays `./data/backups` in both modes.
- **iCloud Drive example:** An operator creates a folder such as `Outwall Backups` in iCloud Drive, then sets in `.env`:
  `OUTWALL_BACKUP_DIR="/Users/<name>/Library/Mobile Documents/com~apple~CloudDocs/Outwall Backups"`.
  The folder must exist before `docker-compose up`; if Docker creates a missing bind source itself, it may be owned by root and iCloud Drive may not sync it.
- **Absolute path for Docker:** Compose interpolation does not expand `~`, so Docker users must provide an absolute host path. Local (non-Docker) server users may use `~`, which Python settings expand. README states this difference.
- **macOS file access:** Docker Desktop, Colima, or OrbStack may need permission to read and write iCloud Drive (`~/Library/Mobile Documents`). If a snapshot write fails or the host mount is empty, the worker logs the error, leaves no final snapshot, and retries on later polls while the operator grants access or switches back to the default folder. The app does not try to bypass macOS permissions.
- **iCloud sync semantics:** The worker writes a hidden temp file in the target folder, verifies it, then renames it atomically on the local filesystem. iCloud Drive syncs the final `.db` file asynchronously; hidden temp files are removed on failure. Retention deletes old worker snapshots in the target folder, and iCloud Drive syncs those deletions. Manual files remain untouched. Sync delays, offline sync, and conflict handling are outside the app's control.
- **No app-managed cloud integration:** No Apple API, credentials, encryption, or upload code is added. iCloud Drive is simply a folder path selected by the user; the same mechanism works with Dropbox, OneDrive, or any mounted disk.

## Failure Modes & Idempotency

- **Concurrent writes during snapshot:** SQLite online backup reads a consistent snapshot; WAL writers are not blocked beyond normal short read locks. A busy timeout avoids transient lock errors.
- **Collision or duplicate tick:** Filename collision suffixes keep files unique; non-blocking tick lock prevents parallel copies; newest-filename interval check prevents duplicates after restart.
- **Copy/integrity failure:** Temp file is deleted; final file is not created; existing snapshots stay; error is logged; next poll retries when due.
- **Backup directory unavailable or unwritable:** Directory creation or copy raises; temp file is cleaned up; no final snapshot is published; the worker logs the error and returns `None`, then retries on later polls because no newer snapshot exists. This covers a blocked or unmounted iCloud folder.
- **Missing DB / in-memory / Postgres:** Skipped silently (debug log); no directory or empty file is created for skipped sources.
- **Retention safety:** Only exact worker-pattern files are pruned; manual backups and non-DB files are never removed.
- **Restart idempotency:** Interval check uses the newest worker snapshot from the configured directory, so restarting inside the interval does not create duplicates; changing the directory starts a new snapshot history in that directory.
- **Shutdown:** Stop event wakes the thread; join timeout 5 seconds; daemon thread cannot block process exit.
- **Tests isolation:** Autouse fixture redirects `OUTWALL_BACKUP_DIR` to `tmp_path`, so no test writes to repo `data/backups` or a real iCloud folder.

## Risks / Trade-offs

- **Disk and iCloud storage growth:** Each snapshot is a full DB copy (tens of MB). Default `keep=7` and 24-hour interval bound usage; retention runs after each successful snapshot. Users with large DBs can lower `OUTWALL_BACKUP_KEEP`. iCloud storage and version history add their own limits.
- **macOS privacy permissions:** iCloud Drive sits under a protected folder. Docker/Colima may need Files & Folders or Full Disk Access permission. README documents this; the default `./data/backups` path avoids the issue.
- **Local-only protection vs. OS sync:** Direct iCloud folder output protects against host loss only after iCloud finishes syncing. Sync is asynchronous and outside app guarantees. Off-host copy of the default folder remains supported.
- **Docker bind-mount permissions:** Container currently runs as root, so snapshots on the host bind mount may be root-owned but are mode `0644` and readable. The host user can copy or delete them because the backup directory is owned by the user.
- **Restore is manual:** Restoring requires stopping the app to avoid a running process holding an old DB/WAL. README documents the exact steps using `/app/backups` from the configured mount.
- **Non-DB files not covered:** Resumes and header JSON are not in SQLite. README notes they need separate copying; scope explicitly excludes them from this slice.
