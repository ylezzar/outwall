## Summary

Adds periodic local SQLite backups for Outwall, with a configurable backup directory that can point to an iCloud Drive synced folder.

- **OpenSpec Change / Slice:** `openspec/changes/archive/2026-12-21-12-local-db-backups/`

## What Changed

- **Backup engine:** Added SQLite online snapshots that include WAL writes, verify `PRAGMA integrity_check`, publish atomically as a single file named `outwall-YYYYMMDD-HHMMSS.db` (UTC), and keep only the newest configured worker snapshots. Manual and unrelated files are preserved.
- **Backup worker:** Added a background worker that runs on startup and each poll interval, skips duplicate or overlapping runs, isolates errors, and starts/stops with the app lifespan.
- **Settings:** Added `OUTWALL_BACKUP_*` settings with bounds validation. `OUTWALL_BACKUP_DIR` accepts absolute paths, paths with spaces, and home-relative `~` paths for local runs.
- **Docker Compose:** Mounted host `${OUTWALL_BACKUP_DIR:-./data/backups}` at `/app/backups` with bind long syntax while keeping `OUTWALL_BACKUP_DIR=/app/backups` inside the container.
- **Docs and deployment:** Updated `.env.example`, `README.md`, and `Dockerfile` with backup settings, an iCloud Drive folder example, macOS file-access notes, sync and retention caveats, and restore steps using `/app/backups`.
- **Tests:** Added offline tests for WAL snapshots, integrity failures, filename collisions, interval and restart deduplication, retention isolation, unavailable directory retry, path expansion, paths with spaces, settings validation, and app lifespan start/stop.
- **OpenSpec:** Proposed, implemented, synced the `local-database-backups` and `self-hosted-deployment` specs, and archived `12-local-db-backups`.
- **Repository rules:** Added the `AGENTS.md` rule that prohibits AI attribution in commits and pull requests.

## Verification

<!-- Commands run and observed results (tests, linter, spec validation, OpenAPI export). -->
- [x] Offline test suite passes (`pytest` — zero live network calls)
- [x] Linter / static checks pass (`ruff check`)
- [x] All CI checks pass locally (`make check`: `ruff check`, offline `pytest`, Alembic migration, OpenAPI drift; plus `make web-check` when touching `web/`) and new tests are covered by `.github/workflows/ci.yml`
- [x] Specs / tasks updated and validated (`openspec validate --all`)

## Checklist
- [x] Branch follows naming convention (`feat/<name>` for slices/features) and is branched/rebased on latest `origin/main`
- [x] Branch is scoped to a single cohesive slice/change
- [x] Every commit uses Conventional Commits with subject line <= 72 characters (clean for rebase merge)
- [x] No personal resumes, PII, `.env` secrets, or local `.db` files included
- [x] Unlisted salaries remain preserved (`unlisted`), never auto-rejected (not touched by this slice)

## Notes for Reviewer
- No schema migration, API change, Web change, or Apple change.
- Backups are local and app-managed only. iCloud Drive is a user-selected folder synced by macOS; there is no cloud upload integration, encryption, or app-managed sync.
- Retention deletes only worker snapshots matching `outwall-YYYYMMDD-HHMMSS.db` (or numeric-suffix variants); manual backups such as `outwall-docker-*.db` and `outwall-local-*.db` stay in place.
- Restore is manual and documented in `README.md`. The restore command uses `/app/backups`, so it reads from whichever host backup folder is configured.
- I did not rebuild or restart the live Docker container. Docker Compose configuration was checked for both the default folder and an absolute iCloud path containing spaces.
