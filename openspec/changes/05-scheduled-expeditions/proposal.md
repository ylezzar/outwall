# Proposal

## Why

Slices 1–4 deliver ATS ingestion, salary-parity filtering, AI Flare scoring, the Scout HQ Web PWA, and Dossier-grounded resume tailoring, yet Outwall still requires manual Expedition triggers, synchronous chunked scoring that aborts on consecutive 429/503 responses, and running Vite and Uvicorn as separate processes. Introducing **Slice 5 (`05-scheduled-expeditions`)** turns Outwall into an autonomous 24/7 job scout that discovers and scores unseen roles on a recurring local-timezone schedule, drains scoring backlogs safely without hitting quota walls, notifies only on newly surfaced high-signal roles without duplicates, and deploys on a single origin via Docker with SQLite or PostgreSQL.

## What Changes

Introduce **Slice 5 (`05-scheduled-expeditions`)** — an end-to-end DB-backed background scoring queue, recurring cron/IANA-timezone Expedition scheduler, deduplicated digest notification system, Settings UI, and single-origin Docker deployment:

**In Scope:**
- **DB-Backed Async Scoring Queue & In-Process Background Worker (`backend/`):**
  - Persist queue state (`scoring_queue_items`, `scoring_worker_state`) and single-flight lease coordination (`worker_leases`) in SQLite (with WAL mode enabled) or PostgreSQL—zero Redis, Celery, or external broker dependencies.
  - Launching any Expedition (manual or scheduled) automatically enqueues newly unseen `ready_for_flare` jobs for background scoring when an automated scorer and Dossier are configured (preserving backward compatibility when `manual_batch` or no Dossier is configured).
  - Add a non-blocking `"Score All Pending"` endpoint (`POST /api/v1/scoring/score-all`, `202 Accepted`) that enqueues and drains the entire `pending_flare` backlog in `pre_score DESC` order until zero remain.
  - Add proactive RPM pacing (`OUTWALL_SCORING_RPM` / `OUTWALL_SCORING_MIN_INTERVAL_SECONDS`), `Retry-After`-aware self-healing cooldown and retry on HTTP `429` / `503` instead of aborting, and an ordered model/provider fallback chain (`OUTWALL_SCORING_FALLBACK_CHAIN`) when a model hits daily quota exhaustion or sustained `503`/`429` failures.
  - Provide single-flight DB lease locking, clean restart recovery of stale `in_flight` items, and live queue status, pause, resume, and retry-failed controls surfaced in `web/` so newly scored Flares stream straight into the Flare Feed.
- **Configurable Recurring Expedition Schedule (`backend/`):**
  - Persist per-user `user_schedules` configuration (`enabled`, 5-field `cron_expression`, IANA `timezone`, optional `company_ids`, `max_batch`, `auto_score`, `notify_enabled`, `notify_min_flare`, and DST-aware `next_run_at`).
  - Execute scheduled `fetch -> pre-filter -> background Flare scoring` on newly unseen jobs only, with strict overlap protection (`running_lock_owner` / `skipped_overlap`) and stale lock recovery.
- **Deduplicated Digest Notification Adapters (`backend/`):**
  - Support pluggable `webhook`, `ntfy`, and `email` (SMTP) adapters configured strictly via `.env` / environment variables (never stored in the DB or returned in API responses).
  - Trigger notifications ONLY when `>= 1` newly scored unnotified job meets the configured Flare threshold (`green` default or `amber`), formatting direct posting links and salary vs. regional floor summaries (explicitly preserving `unlisted` salaries).
  - Deduplicate alerts per job via `user_job_states.notified_at` (stamped only after at least one channel succeeds) and expose `"Send Test Notification"` (`POST /api/v1/notifications/test`).
- **API Extensions, OpenAPI Contract & Scout HQ Settings UI (`backend/` + `web/`):**
  - Add `GET/PUT /api/v1/schedule`, `POST /api/v1/scoring/score-all`, `GET /api/v1/scoring/queue`, `POST /api/v1/scoring/queue/{pause,resume,retry-failed}`, and `POST /api/v1/notifications/test`; extend `POST /api/v1/expeditions` and `GET /health` additively.
  - Regenerate `docs/openapi.json` and `web/src/api/generated.ts`.
  - Add a lightweight `/settings` panel in `web/`, `"Score All Pending"` and live queue status/pause/resume controls on Expeditions and the app shell, and automatic Flare Feed cache refresh as background scores arrive.
- **Single-Origin Self-Hosted Deployment (`Dockerfile`, `docker-compose.yml`):**
  - Serve built `web/dist` static PWA assets and SPA client routes directly from FastAPI when `OUTWALL_STATIC_DIR` is configured without intercepting `/api/*` or `/health`.
  - Provide a multi-stage `Dockerfile` (Node 24 PWA build + Python 3.12 + Typst CLI runtime) and `docker-compose.yml` supporting SQLite (local Mac `./data` volume) or PostgreSQL (`DATABASE_URL` via optional `postgres` profile), plus `.dockerignore` and `.env.example`.
- **Offline Verification & CI Coverage:**
  - Wire new 100% offline mocked pytest, Vitest, and Playwright E2E test suites into `Makefile` (`make check`, `make web-check`) and `.github/workflows/ci.yml`.

**Out of Scope:**
- External queue or broker infrastructure (Redis, Celery, RabbitMQ, Dramatiq).
- Native macOS/iOS SwiftUI client (`06-apple-native-swiftui`) and Apple Push Notifications (APNs).
- Multi-user authentication/login UI (multi-user table scoping via `user_id` FKs is preserved while Day 1 continues with `local-default`).
- Persisting webhook secrets, ntfy tokens, SMTP passwords, or LLM API keys in the database or returning secrets from API endpoints.
- Automated job application submission on external ATS portals.

## Capabilities

### New Capabilities
- `background-scoring-queue`: DB-backed async Flare scoring queue (`scoring_queue_items`, `scoring_worker_state`, `worker_leases`), SQLite WAL / PostgreSQL concurrency safety, proactive RPM pacing, `Retry-After` cooldown recovery, ordered provider/model fallback chain, single-flight locking, pause/resume/retry controls, and startup recovery.
- `scheduled-expeditions`: Per-user recurring cron + IANA timezone schedule persistence (`user_schedules`), DST-aware next-run calculation, newly-unseen-only scheduled fetch/filter/enqueue execution, and strict overlap protection.
- `digest-notifications`: Environment-configured `webhook`, `ntfy`, and `email` (SMTP) digest adapters, Flare-threshold filtering with direct links and salary-vs-floor summaries, per-job `notified_at` deduplication, and synthetic test notifications.
- `self-hosted-deployment`: Single-origin FastAPI static PWA + API serving (`OUTWALL_STATIC_DIR`), multi-stage `Dockerfile` (Node 24 + Python 3.12 + Typst CLI), `docker-compose.yml` (SQLite default + PostgreSQL profile), and graceful worker shutdown.

### Modified Capabilities
- `expedition-api`: Add `auto_score`, `trigger_source`, and `queued_for_scoring` on expedition execution/responses, additive worker/scheduler summary on `GET /health`, and new endpoints for schedule management, scoring queue control/`score-all`, and test notifications.
- `flare-scoring-engine`: Expose structured `Retry-After`, HTTP status, and quota-exhaustion classification on transient scoring errors and support ordered `provider:model` fallback chain parsing and credential validation.
- `scout-hq-web-app`: Add `Settings` navigation & `/settings` view (schedule, notification channel status, fallback chain summary, test notification), `"Score All Pending"` action, live background scoring queue status/pause/resume controls, and automatic Flare Feed refresh as scores stream in.

## Impact

- **Database & Migrations:** `0005_scheduled_expeditions` Alembic migration adding `worker_leases`, `scoring_queue_items`, `scoring_worker_state`, `user_schedules`, `expeditions.trigger_source`, and `user_job_states.notified_at`, plus SQLite WAL pragmas in `backend/src/outwall/database.py`.
- **Backend Packages & Dependencies:** New `backend/src/outwall/worker/` and `backend/src/outwall/notifications/` packages, `routes_schedule.py` and `routes_scoring_queue.py`, updates to `config.py`, `models.py`, `schemas.py`, `main.py`, `scoring/`, `services/expedition.py`, and `croniter`, `tzdata`, `psycopg[binary]` in `backend/pyproject.toml`.
- **OpenAPI & Web (`web/`):** Refreshed `docs/openapi.json` and `web/src/api/generated.ts`; new `web/src/features/settings/`, `ScoringQueueBanner`, and updates to `AppShell.tsx`, `ExpeditionsPage.tsx`, `client.ts`, `types.ts`, and `queries.ts`.
- **Deployment & CI:** New `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`, and offline test suites (`test_scoring_queue.py`, `test_scheduler.py`, `test_notifications.py`, `test_static_serving.py`, Vitest & Playwright specs) verified by `make check` and `make web-check` in `.github/workflows/ci.yml`.
