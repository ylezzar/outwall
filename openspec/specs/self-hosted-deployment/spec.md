# self-hosted-deployment Specification

## Purpose

Package Outwall for clean 24/7 self-hosted execution on macOS or Linux VPS via a single-origin FastAPI static PWA server, multi-stage Docker image with Typst CLI, and Docker Compose support for SQLite or PostgreSQL.

## Requirements

### Requirement: Single-Origin Static PWA and API Serving
When `OUTWALL_STATIC_DIR` points to a built `web/dist` directory, the FastAPI application SHALL serve static assets, PWA manifest/icons, and `index.html` SPA fallback for client routes while never intercepting `/api/*`, `/health`, `/docs`, `/redoc`, or `/openapi.json`.

#### Scenario: Built SPA routes and manifest serve cleanly on the API origin
- **WHEN** `OUTWALL_STATIC_DIR` is configured with built frontend assets and a client requests `/`, `/settings`, `/expeditions`, `/manifest.webmanifest`, or `/health`
- **THEN** `/health` MUST return JSON `200 OK`, `/manifest.webmanifest` MUST return the web manifest, and client SPA routes MUST return `index.html` `200 OK`

#### Scenario: Unknown API routes return JSON 404 rather than HTML fallback
- **WHEN** `OUTWALL_STATIC_DIR` is configured and a client requests `/api/v1/nonexistent-endpoint`
- **THEN** the server MUST return a JSON `404 Not Found` response and MUST NOT serve `index.html`

### Requirement: Multi-Stage Container Image and Dual-Database Compose Stack
The repository SHALL include a multi-stage `Dockerfile` (building `web/` and packaging Python 3.12, Typst CLI, and Alembic startup migrations into a single-worker Uvicorn runtime), a `docker-compose.yml` supporting SQLite (default `./data` volume) or PostgreSQL (`DATABASE_URL` via optional `postgres` profile), and `.env.example`.

#### Scenario: Container startup migrates database and handles graceful shutdown
- **WHEN** the container starts against SQLite or PostgreSQL (`DATABASE_URL`) and later receives `SIGTERM`
- **THEN** startup MUST run `alembic upgrade head` before serving traffic on port `8000`, and shutdown MUST stop the background scoring worker and scheduler threads cleanly without leaving orphaned active leases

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
