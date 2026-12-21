# Spec Delta

## MODIFIED Requirements

### Requirement: Persistent Local Database Snapshot Directory
The Docker Compose stack SHALL mount the host backup directory selected by `OUTWALL_BACKUP_DIR` (default `./data/backups`) at `/app/backups`, set container `OUTWALL_BACKUP_DIR=/app/backups`, and accept absolute host paths with spaces, so snapshots survive container recreation or volume loss and may live in an iCloud Drive synced folder. `.env.example` and `README.md` SHALL document backup settings, iCloud path setup, and restore steps.

#### Scenario: Container snapshots are written to the host-mounted backup directory
- **WHEN** the Outwall container runs from `docker-compose.yml` against SQLite with `OUTWALL_BACKUP_DIR` unset
- **THEN** periodic snapshots MUST be written to `/app/backups`, which MUST map to host `./data/backups`, and removing the stack or the `outwall_data` volume MUST NOT delete those host snapshot files

#### Scenario: Operator points Docker backups at an iCloud Drive synced folder
- **WHEN** `.env` sets `OUTWALL_BACKUP_DIR` to an absolute iCloud Drive folder path containing spaces and the stack starts
- **THEN** that host folder MUST be mounted at `/app/backups`, the container setting MUST remain `/app/backups`, snapshots MUST appear in the iCloud Drive folder, and restore steps MUST read from `/app/backups` using the same configured folder

#### Scenario: Backup settings and restore steps are documented
- **WHEN** an operator reads `.env.example` or `README.md`
- **THEN** they MUST find the backup settings, how to configure an iCloud Drive host path for Docker and a home-relative path for local runs, the Docker file-access note, and steps to stop the app, restore a chosen snapshot from the configured backup directory, and start the app again
