# Tasks

## 1. Backup Engine, Settings & Worker

- [x] 1.1 Add backup settings (`backup_enabled`, `backup_dir`, `backup_interval_hours`, `backup_keep`, `backup_poll_seconds`) with bounds validation to `backend/src/outwall/config.py`.
- [x] 1.2 Implement `backend/src/outwall/services/backup.py` with `sqlite_source_path`, `create_snapshot` (SQLite online backup into a temp file, `journal_mode=DELETE`, `integrity_check`, atomic rename), worker snapshot name matching/ordering, `newest_snapshot`, and `prune_snapshots` that only deletes oldest matching worker files.
- [x] 1.3 Implement `backend/src/outwall/worker/backup.py` with `BackupWorker` (daemon thread, startup tick + poll loop, interval check from newest snapshot, non-overlapping tick lock, error isolation, start/stop/status) and wire it into `backend/src/outwall/main.py` lifespan and `app.state.backup_worker`.

## 2. Deployment Config & Documentation

- [x] 2.1 Update `Dockerfile`, `docker-compose.yml` (host bind mount `./data/backups:/app/backups` and `OUTWALL_BACKUP_DIR=/app/backups`), `.env.example`, and `README.md` with backup settings, snapshot location, off-host copy note, and manual restore steps.

## 3. Offline Tests & CI Coverage

- [x] 3.1 Add `backend/tests/test_backup.py` covering WAL-inclusive snapshots, single-file output, integrity, filename collision suffix, interval and restart deduplication, retention isolation of manual/unrelated files, temp-file cleanup on copy/integrity failure, skipped missing/in-memory/Postgres/disabled cases, settings validation, and app lifespan start/stop. Add an autouse backup-dir isolation fixture in `backend/tests/conftest.py`.
- [x] 3.2 Verify `pytest` collects and passes the new tests through `make check` and `.github/workflows/ci.yml` (no CI changes needed if auto-collected; confirm test file is under `backend/tests`), and run `make check` locally with zero live network calls.

## 4. Workflow Follow-up

- [x] 4.1 Validate OpenSpec (`openspec validate --all`), sync the delta specs into main specs (`local-database-backups` new/updated, `self-hosted-deployment` updated), and archive `12-local-db-backups` under `openspec/changes/archive/` after the iCloud path work is complete.
- [x] 4.2 Commit the base slice changes plus the `AGENTS.md` no-AI-attribution rule on `feat/12-local-db-backups` with Conventional Commits (no push).

## 5. iCloud Drive / User-Selected Backup Directory

- [x] 5.1 Expand a leading `~` in `Settings.backup_dir` in `backend/src/outwall/config.py` while preserving paths with spaces; add offline tests for home-relative expansion, snapshot creation in a directory path with spaces, and worker error isolation when the backup directory cannot be written.
- [x] 5.2 Update `docker-compose.yml` so the host backup bind mount uses `${OUTWALL_BACKUP_DIR:-./data/backups}` at `/app/backups`, keeping container `OUTWALL_BACKUP_DIR=/app/backups`; verify `docker-compose config` with an absolute path containing spaces.
- [x] 5.3 Update `.env.example` and `README.md` with the iCloud Drive folder example (quoted absolute path), create-folder and Docker file-access notes, `~` behavior for local runs, iCloud sync/retention caveats, and restore steps that read `/app/backups` from the configured host mount.
- [x] 5.4 Re-run offline tests and checks (`backend/.venv/bin/pytest -v backend/tests/test_backup.py`, `make check`), `openspec validate --all`, and `docker-compose config`; confirm new tests remain auto-covered by `.github/workflows/ci.yml` and `Makefile`.
- [x] 5.5 Commit the iCloud path changes as part of slice 12 on `feat/12-local-db-backups` with clean propose -> apply -> archive history (no push), then update `.github/pull_request_template.md` when the PR is requested.
