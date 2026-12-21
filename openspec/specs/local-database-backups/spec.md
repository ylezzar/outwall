# local-database-backups Specification

## Purpose

Provide periodic, validated local snapshots of the Outwall SQLite database so a bad migration, accidental deletion, or file corruption does not destroy the user's Dossier, job pipeline, and scoring history.

## Requirements

### Requirement: WAL-Safe Online SQLite Snapshot
The backup service SHALL create each snapshot from a file-backed SQLite database using the SQLite online backup API, so rows committed in WAL mode are included, and SHALL write the snapshot as a self-contained single-file database in the configured backup directory.

#### Scenario: Snapshot includes committed rows that are still in the WAL
- **WHEN** the source SQLite database is in WAL mode with committed rows not yet checkpointed into the main file and the backup worker runs a due snapshot
- **THEN** the created snapshot file MUST contain those committed rows, pass `PRAGMA integrity_check` with result `ok`, and have no dependency on the source `-wal` or `-shm` files

#### Scenario: Snapshot file name is deterministic and unique
- **WHEN** a snapshot is created at a UTC time
- **THEN** the final file MUST be named `outwall-YYYYMMDD-HHMMSS.db` using that UTC time, with a numeric suffix such as `-1` when a file with that name already exists, and MUST appear only after the snapshot is complete and verified

### Requirement: Atomic Validated Snapshots and Failure Isolation
The backup service SHALL copy into a temporary file in the backup directory, verify integrity before publishing, and remove the temporary file on any failure so no partial or corrupt snapshot is left visible.

#### Scenario: Integrity check failure removes the temporary snapshot
- **WHEN** the copy or `PRAGMA integrity_check` fails during a snapshot
- **THEN** the backup service MUST delete the temporary file, MUST NOT create a final snapshot file for that run, MUST keep existing snapshots unchanged, and MUST NOT stop the background worker loop

#### Scenario: Missing or unsupported database sources are skipped
- **WHEN** the backup worker ticks for a missing SQLite file, an in-memory SQLite URL, or a non-SQLite database URL
- **THEN** it MUST create no file and MUST NOT error, logging a skip at debug level where useful

### Requirement: Backup Schedule Without Duplicate Snapshots
The backup worker SHALL run a check on start and then at each poll interval, creating a snapshot only when no matching snapshot exists or the newest matching snapshot is at least the configured interval old.

#### Scenario: Repeated ticks inside the interval do not create extra snapshots
- **WHEN** the worker creates a snapshot at time `T` and ticks again at `T + 23h` with `OUTWALL_BACKUP_INTERVAL_HOURS=24`
- **THEN** the second tick MUST create no snapshot, and a tick at `T + 24h` MUST create a new snapshot

#### Scenario: Restart inside the interval does not duplicate a snapshot
- **WHEN** a matching snapshot already exists from time `T` and a new worker instance ticks at `T + 1h` with a 24-hour interval
- **THEN** the new worker MUST NOT create another snapshot

#### Scenario: Overlapping ticks are prevented
- **WHEN** a snapshot is already running and another tick is triggered
- **THEN** the second tick MUST return without starting a second snapshot

### Requirement: Rolling Retention Preserves Unrelated Files
After each successful snapshot, the backup service SHALL keep only the newest configured number of worker-created snapshot files and SHALL delete only older files whose names match the worker snapshot pattern.

#### Scenario: Retention deletes only the oldest worker snapshots
- **WHEN** the backup directory contains more than `OUTWALL_BACKUP_KEEP` files matching `outwall-YYYYMMDD-HHMMSS.db` (or its numeric-suffix form) plus unrelated files such as `outwall-docker-2026-12-17.db`, `outwall-local-2026-12-16.db`, and `notes.txt`
- **THEN** after a successful snapshot only the newest `OUTWALL_BACKUP_KEEP` worker snapshots MUST remain, and all unrelated files MUST remain untouched

### Requirement: Configurable Backup Worker Lifecycle
The backend SHALL configure local snapshots through `OUTWALL_BACKUP_*` settings, reject out-of-range values, and start and stop the backup worker with the app lifespan when background workers are enabled.

#### Scenario: Default backup settings are applied
- **WHEN** settings load without any `OUTWALL_BACKUP_*` environment variables or `.env` entries
- **THEN** `backup_enabled` MUST be `true`, `backup_dir` MUST be `data/backups`, `backup_interval_hours` MUST be `24`, `backup_keep` MUST be `7`, and `backup_poll_seconds` MUST be `60`

#### Scenario: Worker starts with the app and stops cleanly
- **WHEN** the FastAPI app starts with background workers enabled and backup enabled against a file-backed SQLite database in a writable backup directory, then shuts down
- **THEN** `app.state.backup_worker` MUST report running during startup, a snapshot MUST be created in the configured backup directory, and after shutdown the worker MUST report stopped

#### Scenario: Disabled backups or disabled background workers do not create snapshots
- **WHEN** `OUTWALL_BACKUP_ENABLED=false` or background workers are disabled
- **THEN** the backup worker MUST create no snapshot files

#### Scenario: Invalid backup settings are rejected
- **WHEN** settings set `OUTWALL_BACKUP_KEEP=0`, `OUTWALL_BACKUP_INTERVAL_HOURS=0`, or `OUTWALL_BACKUP_POLL_SECONDS=0`
- **THEN** configuration validation MUST fail instead of running with unsafe backup values

### Requirement: User-Selected Backup Directory Paths
The backup service SHALL accept any writable backup directory path through `OUTWALL_BACKUP_DIR`, including absolute paths, paths with spaces, and home-relative paths starting with `~`, so operators can write snapshots to a local folder or an operating-system-synced folder such as iCloud Drive.

#### Scenario: Home-relative backup directory is expanded
- **WHEN** settings set `OUTWALL_BACKUP_DIR` to `~/Library/Mobile Documents/com~apple~CloudDocs/Outwall Backups` with a writable test home directory
- **THEN** settings MUST resolve `~` to that home directory while keeping the spaces, and a snapshot MUST be written into the resolved directory

#### Scenario: Snapshot works in a backup directory path with spaces
- **WHEN** the configured backup directory path contains spaces and is writable
- **THEN** the backup service MUST create the directory if needed and write the verified single-file snapshot there without path splitting errors

#### Scenario: Unwritable or unavailable backup directory is isolated
- **WHEN** the configured backup directory cannot be created or written, such as an unavailable iCloud Drive folder
- **THEN** the worker MUST log the error, leave no partial final snapshot, keep existing snapshots, return without stopping, and retry on later polls
