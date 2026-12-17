# Tasks

## 1. Schema, Config & Dependencies

- [x] 1.1 Add `croniter>=3.0.0`, `tzdata>=2024.2`, and `psycopg[binary]>=3.2.0` to `backend/pyproject.toml`, and extend `Settings` (`backend/src/outwall/config.py`) with `workers_enabled`, `scoring_rpm`, `scoring_min_interval_seconds`, `scoring_fallback_chain`, `scoring_fallback_failure_threshold`, `scoring_default_cooldown_seconds`, `scoring_lease_ttl_seconds`, `schedule_lock_ttl_seconds`, `scheduler_poll_seconds`, `static_dir`, `public_url`, and `.env`-only `notify_webhook_*`, `notify_ntfy_*`, and `notify_smtp_*` settings.
- [x] 1.2 Update `backend/src/outwall/database.py` to enable `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, and `PRAGMA synchronous=NORMAL` for file-backed SQLite connections while remaining PostgreSQL-compatible.
- [x] 1.3 Add `WorkerLease`, `ScoringQueueItem` (with `uq_scoring_queue_user_job` and claim index), `ScoringWorkerState`, and `UserSchedule` ORM models plus `Expedition.trigger_source` and `UserJobState.notified_at` in `backend/src/outwall/models.py`, add Pydantic v2 schemas in `backend/src/outwall/schemas.py`, and ensure `seed_defaults` initializes a default disabled `UserSchedule` and `ScoringWorkerState` for `local-default`.
- [x] 1.4 Create Alembic migration `backend/alembic/versions/0005_scheduled_expeditions.py` (`down_revision = "0004_dossier_education_publications"`) using guarded `sa.inspect(bind)` + `batch_alter_table` for SQLite/PostgreSQL compatibility, update `backend/tests/test_schema_and_seed.py`, and verify `make migrate-check`.

## 2. Scoring Engine Resilience (Retry-After, Quota Classification & Fallback Chain)

- [x] 2.1 Extend `ScorerTransientError` (`backend/src/outwall/scoring/base.py`) with `status_code`, `retry_after_seconds`, and `is_quota_exhausted`, and update `_HttpJsonScorer` (`backend/src/outwall/scoring/providers.py`) to parse integer and HTTP-date `Retry-After` headers and classify daily quota exhaustion (`RESOURCE_EXHAUSTED`, `insufficient_quota`, daily limit 429s) cleanly.
- [x] 2.2 Implement ordered `provider:model` fallback chain resolution (`OUTWALL_SCORING_FALLBACK_CHAIN`) in `backend/src/outwall/scoring/providers.py`, skipping targets lacking credentials with non-secret availability summaries and exposing chain metadata without ever leaking API keys.

## 3. DB-Backed Scoring Queue & In-Process Worker

- [x] 3.1 Implement `backend/src/outwall/worker/leases.py` and `backend/src/outwall/worker/queue.py` providing atomic single-flight `worker_leases` acquisition/renewal/release, startup recovery of stale `in_flight` rows, idempotent `enqueue_jobs` (and `enqueue_all_pending`), `pre_score DESC` chunk claiming, pause/resume/retry-failed helpers, and non-secret queue status aggregation.
- [x] 3.2 Update `backend/src/outwall/services/expedition.py` (`run_expedition`) to accept `trigger_source` (`"manual"` | `"scheduled"`) and track newly unseen `ready_for_flare` job IDs so expeditions auto-enqueue only newly unseen ready jobs when `auto_score` is enabled with a valid automated scorer and Dossier.
- [x] 3.3 Implement `backend/src/outwall/worker/runner.py` (`ScoringWorker`) with daemon thread lifecycle + deterministic `run_once(now=...)`, proactive RPM pacing, `Retry-After` cooldown recovery, automatic fallback across `provider:model` targets on quota exhaustion or sustained `429`/`503` failures, hard-rule enforcement via `_persist_evaluated_state`, and post-batch digest notification dispatch.

## 4. Recurring Expedition Scheduler & Overlap Protection

- [x] 4.1 Implement `backend/src/outwall/services/schedule.py` for 5-field cron (`croniter`) and IANA timezone (`zoneinfo.ZoneInfo`) validation, DST-aware UTC `next_run_at` computation, and `GET`/`PUT` schedule persistence.
- [x] 4.2 Implement `backend/src/outwall/worker/scheduler.py` (`ExpeditionScheduler`) with deterministic `tick(now=...)`, strict overlap protection via `user_schedules.running_lock_owner` (`last_status = "skipped_overlap"`), stale lock/expedition recovery on startup, and newly-unseen-only auto-enqueueing.
- [x] 4.3 Wire `ScoringWorker` and `ExpeditionScheduler` into `create_app` lifespan (`backend/src/outwall/main.py`) with `enable_background_workers: bool | None = None` override (defaulting off or configurable in tests) and clean `SIGTERM` shutdown/lease release.

## 5. Digest Notification Adapters & Deduplication

- [x] 5.1 Implement `backend/src/outwall/notifications/` (`base.py`, `webhook.py`, `ntfy.py`, `email.py`, `service.py`) reading configuration strictly from `.env` `Settings` with injectable HTTP/SMTP transports for offline testing.
- [x] 5.2 Implement threshold filtering (`green` default or `amber`), digest formatting (direct posting URLs, Flare/AI score, territory, and salary vs. regional floor summary preserving `unlisted`), atomic `user_job_states.notified_at` stamping only when at least one adapter succeeds, and `send_test_notification` leaving `notified_at` untouched.

## 6. REST API Endpoints, Single-Origin Static Serving & OpenAPI Contract

- [x] 6.1 Implement `backend/src/outwall/api/routes_scoring_queue.py` (`POST /api/v1/scoring/score-all` returning `202 Accepted`, `GET /api/v1/scoring/queue`, `POST /api/v1/scoring/queue/pause`, `POST /api/v1/scoring/queue/resume`, `POST /api/v1/scoring/queue/retry-failed`) and `backend/src/outwall/api/routes_schedule.py` (`GET /api/v1/schedule`, `PUT /api/v1/schedule`, `POST /api/v1/notifications/test`).
- [x] 6.2 Extend `backend/src/outwall/api/routes_expeditions.py` (`auto_score`, `trigger_source`, `queued_for_scoring` auto-enqueue) and `backend/src/outwall/api/routes_health.py` (additive worker/scheduler status), register new routers and `OUTWALL_STATIC_DIR` SPA static serving (never intercepting `/api/*` or `/health`) in `backend/src/outwall/main.py`, and regenerate `docs/openapi.json` via `make openapi`.

## 7. Self-Hosted Docker & Compose Deployment

- [x] 7.1 Add multi-stage `Dockerfile` (Node 24 PWA build + Python 3.12-slim + Typst CLI + Alembic entrypoint + `--workers 1` Uvicorn), `.dockerignore`, `docker-compose.yml` (default SQLite `./data:/app/data` + optional `postgres` profile via `DATABASE_URL`), and `.env.example` documenting all scoring, schedule, notification, and DB settings without secrets.

## 8. Backend Offline Fixture Tests

- [x] 8.1 Extend `backend/tests/test_scoring_engine.py` for `Retry-After` (seconds + HTTP-date), daily quota vs. transient 429/503 classification, and ordered fallback chain credential filtering.
- [x] 8.2 Write `backend/tests/test_scoring_queue.py` covering SQLite WAL concurrent access, expedition auto-enqueue, `score-all` `202 Accepted` backlog drain in `pre_score DESC` order, RPM pacing, `Retry-After` cooldown + automatic recovery, quota/503 fallback chain transitions, single-flight lease blocking, pause/resume across restart, retry-failed, and stale `in_flight` recovery.
- [x] 8.3 Write `backend/tests/test_scheduler.py`, `backend/tests/test_notifications.py`, and `backend/tests/test_static_serving.py` covering cron/DST next-run math, `422` validation, newly-unseen-only scheduled runs, overlap skipping, stale lock recovery, webhook/ntfy/email mocked delivery, zero-alert when empty, `notified_at` deduplication + failure retry safety, test notifications, and SPA static serving vs. API JSON `404`.
- [x] 8.4 Run `make check` locally to verify Ruff lint, full offline pytest suite, Alembic migration check, and OpenAPI schema check pass cleanly.

## 9. Web PWA Settings Panel, Live Queue Controls & Offline Tests

- [x] 9.1 Regenerate `web/src/api/generated.ts` via `make web-types`, add typed API methods (`getSchedule`, `updateSchedule`, `getScoringQueue`, `scoreAllPending`, `pauseScoringQueue`, `resumeScoringQueue`, `retryFailedScoringQueue`, `sendTestNotification`) in `web/src/api/client.ts` and `web/src/api/types.ts`, and add TanStack Query hooks (including active polling and automatic `["jobs"]` invalidation when `completed_in_run` advances) in `web/src/api/queries.ts`.
- [x] 9.2 Add `Settings` navigation item and `/settings` route in `web/src/components/AppShell.tsx` and `web/src/App.tsx`, and implement `web/src/features/settings/SettingsPage.tsx` (schedule cron/preset + IANA timezone + company scope + notification threshold editor, read-only channel/fallback status badges, and `"Send Test Notification"` feedback).
- [x] 9.3 Implement `ScoringQueueBanner` / status bar in `web/src/features/expeditions/ScoringQueueBanner.tsx`, wire `"Score All Pending"` + live Pause/Resume/Retry Failed controls into `web/src/features/expeditions/ExpeditionsPage.tsx`, and surface a compact live scoring status indicator in `AppShell.tsx` so newly scored Flares stream straight into the Flare Feed.
- [x] 9.4 Add OpenAPI-typed fixtures in `web/src/test/fixtures.ts`, write Vitest tests (`web/src/features/settings/SettingsPage.test.tsx` and queue/streaming tests in `ExpeditionsPage.test.tsx` / `FlareFeedPage.test.tsx`), and extend `web/e2e/smoke.spec.ts` to verify `/settings`, test notification, `"Score All Pending"`, pause/resume, and streaming Flare Feed updates offline.

## 10. CI Verification & Final Checks

- [x] 10.1 Confirm all new backend and frontend test files are automatically executed by `.github/workflows/ci.yml` (`backend-checks` and `web-checks`) and `Makefile` (`make check` and `make web-check`), and verify both `make check` and `make web-check` pass locally with zero live network calls.
