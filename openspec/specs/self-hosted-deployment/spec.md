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
