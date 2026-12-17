# Design

## Context

See [proposal.md](./proposal.md) for motivation and scope, and `specs/` for behavioral requirements.

Slices 1–4 established the FastAPI backend (SQLAlchemy 2.0 + Alembic with SQLite default and Postgres-compatible schema), multi-provider LLM client patterns (`gemini`, `openai`, `anthropic`, `ollama`), deterministic Stage-2 filtering, `UserJobState` triage persistence, Typst resume tailoring, and the React/TypeScript/Tailwind Scout HQ Web PWA (`web/`). Slice 5 (`05-scheduled-expeditions`) adds autonomous background execution—a DB-backed async scoring queue, recurring local-timezone expeditions, deduplicated digest alerts, a Settings UI, and single-origin Docker deployment—without introducing Redis, Celery, or external worker infrastructure.

## Goals / Non-Goals

**Goals:**
- Keep all scheduling, scoring queue, worker state, and notification deduplication strictly user-scoped (`user_id` FK) on top of the Shared Ingestion catalog (`companies`, `jobs`, `expeditions`) plus a lightweight shared lease table (`worker_leases`).
- Run 100% in-process inside a single Uvicorn worker using SQLite WAL (with busy timeout) or PostgreSQL (`DATABASE_URL`), with deterministic `run_once()` / `tick()` entry points for offline tests.
- Never abort large scoring backlogs on rate-limit bursts (`429`) or transient `503`s: pace proactively, respect `Retry-After`, fall back cleanly across an ordered `provider:model` chain, and recover cleanly across restarts.
- Never store API keys, webhook URLs/tokens, ntfy tokens, or SMTP credentials in the database or expose them via REST endpoints.
- Serve the built `web/` PWA and FastAPI API from one origin in Docker without breaking existing local `make dev` + `make web-dev` workflows.

**Non-Goals:**
- External message brokers or distributed worker clusters (Redis, Celery, Dramatiq, multi-process Uvicorn workers).
- Native macOS/iOS SwiftUI views or APNs delivery (`06-apple-native-swiftui`).
- Multi-tenant login/OAuth UI (Day 1 remains `local-default` while preserving `user_id` scoping).

## Decisions

### 1. Shared Ingestion / Coordination vs. User-Scoped Data Boundary

Outwall maintains strict separation between shared catalog/coordination tables and user-owned tables:

- **Shared Ingestion & Coordination Tables:**
  - `companies`, `jobs` (unchanged).
  - `expeditions` (adds `trigger_source: String(32)`, nullable=`False`, default `"manual"` — `"manual"` or `"scheduled"`).
  - **New `worker_leases`:** Single-flight coordination table without `user_id` FK (`lease_name: String(64)` PK, `owner_id: String(64)`, `acquired_at: DateTime(timezone=True)`, `heartbeat_at: DateTime(timezone=True)`, `expires_at: DateTime(timezone=True)`). Ensures at most one scoring worker or scheduler loop processes at a time even if multiple processes point at the same DB.
- **User-Scoped Tables (`user_id` FK -> `users.id` ON DELETE CASCADE):**
  - `users`, `territories`, `dossiers`, `tailor_sessions` (unchanged).
  - `user_job_states`: Adds `notified_at: DateTime(timezone=True) | None` (indexed) for per-user, per-job notification deduplication.
  - **New `scoring_queue_items`:**
    - `id`: `String(36)` PK
    - `user_id`: `String(128)` FK -> `users.id` (`ON DELETE CASCADE`), indexed
    - `job_id`: `String(36)` FK -> `jobs.id` (`ON DELETE CASCADE`), indexed
    - `expedition_id`: `String(36)` FK -> `expeditions.id` (`ON DELETE SET NULL`), nullable
    - `status`: `String(24)` (`"queued"` | `"in_flight"` | `"completed"` | `"failed"`)
    - `priority_score`: `Integer` (`pre_score` snapshot for `DESC` ordering)
    - `attempts`: `Integer` (`default=0`)
    - `next_attempt_at`: `DateTime(timezone=True) | None`
    - `locked_by`: `String(64) | None`
    - `locked_at`: `DateTime(timezone=True) | None`
    - `last_error`: `Text | None`
    - `created_at`, `updated_at`: `DateTime(timezone=True)`
    - Constraints & Indexes: `UniqueConstraint("user_id", "job_id", name="uq_scoring_queue_user_job")`; composite index `ix_scoring_queue_claim` on `(status, next_attempt_at, priority_score)`.
  - **New `scoring_worker_state`:**
    - `user_id`: `String(128)` PK, FK -> `users.id` (`ON DELETE CASCADE`)
    - `paused`: `Boolean` (`default=False`)
    - `status`: `String(24)` (`"idle"` | `"running"` | `"cooling_down"` | `"paused"` | `"error"`)
    - `active_provider`: `String(32) | None`
    - `active_model`: `String(128) | None`
    - `fallback_index`: `Integer` (`default=0`)
    - `cooldown_until`: `DateTime(timezone=True) | None`
    - `consecutive_failures`: `Integer` (`default=0`)
    - `completed_in_run`: `Integer` (`default=0`)
    - `failed_in_run`: `Integer` (`default=0`)
    - `last_error`: `Text | None`
    - `last_activity_at`: `DateTime(timezone=True) | None`
    - `updated_at`: `DateTime(timezone=True)`
  - **New `user_schedules`:**
    - `id`: `String(36)` PK
    - `user_id`: `String(128)` FK -> `users.id` (`ON DELETE CASCADE`), unique (`uq_user_schedules_user_id`)
    - `enabled`: `Boolean` (`default=False`)
    - `cron_expression`: `String(64)` (`default="0 8 * * *"`)
    - `timezone`: `String(64)` (`default="America/Toronto"`)
    - `company_ids_json`: `JSON | None` (`list[str] | None`, nullable — `None` means all enabled companies)
    - `max_batch`: `Integer` (`default=50`)
    - `auto_score`: `Boolean` (`default=True`)
    - `notify_enabled`: `Boolean` (`default=True`)
    - `notify_min_flare`: `String(16)` (`default="green"`, `"green"` | `"amber"`)
    - `next_run_at`: `DateTime(timezone=True) | None`
    - `last_run_at`: `DateTime(timezone=True) | None`
    - `last_expedition_id`: `String(36)` FK -> `expeditions.id` (`ON DELETE SET NULL`), nullable
    - `last_status`: `String(32) | None` (`"completed"` | `"skipped_overlap"` | `"failed"`)
    - `last_error`: `Text | None`
    - `running_lock_owner`: `String(64) | None`
    - `running_lock_acquired_at`: `DateTime(timezone=True) | None`
    - `created_at`, `updated_at`: `DateTime(timezone=True)`

### 2. Database Engine, SQLite WAL, and Alembic Migration (`0005_scheduled_expeditions`)

- **SQLite WAL Pragmas (`backend/src/outwall/database.py`):**
  - On every SQLite connection event in `create_db_engine()`, execute:
    - `PRAGMA foreign_keys=ON`
    - For file-backed SQLite (`url.database not in (None, "", ":memory:")`): `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, `PRAGMA synchronous=NORMAL`.
  - Allows the background scoring thread, scheduler thread, and FastAPI request handlers to read concurrently and serialize short transactions cleanly without `OperationalError: database is locked`.
- **PostgreSQL Compatibility:**
  - Add `psycopg[binary]>=3.2.0` to `backend/pyproject.toml` so `DATABASE_URL=postgresql+psycopg://...` works out of the box.
  - All new queries avoid SQLite-only syntax; lease acquisition and item claiming use portable atomic `UPDATE ... WHERE` checks (or `with_for_update(skip_locked=True)` on Postgres when needed, backed by a single-flight `worker_leases` row).
- **Alembic Migration `0005_scheduled_expeditions.py`:**
  - `down_revision = "0004_dossier_education_publications"`.
  - Uses `sa.inspect(bind)` existence guards and `batch_alter_table` for `expeditions.trigger_source` and `user_job_states.notified_at` so `Base.metadata.create_all` + `alembic upgrade head` and `downgrade` cycles are 100% idempotent on both SQLite and PostgreSQL.
- **Seed Defaults (`seed.py`):**
  - Ensure `local-default` receives a default disabled `UserSchedule` (`enabled=False`, `cron_expression="0 8 * * *"`, `timezone="America/Toronto"`) and `ScoringWorkerState` (`status="idle"`) on startup.

### 3. Scoring Engine Enhancements (`backend/src/outwall/scoring/`)

- **`ScorerTransientError` Metadata (`scoring/base.py`):**
  - Extend `ScorerTransientError` with optional attributes: `status_code: int | None = None`, `retry_after_seconds: float | None = None`, and `is_quota_exhausted: bool = False`.
- **`Retry-After` & Quota Classification (`scoring/providers.py`):**
  - Parse `Retry-After` response header on `429`/`503`: supports integer seconds (`"45"`) and HTTP-date (`email.utils.parsedate_to_datetime`) clamped to `>= 0`.
  - Classify `is_quota_exhausted = True` when `status_code == 429` and error detail/body matches daily/project quota indicators (`RESOURCE_EXHAUSTED`, `quota`, `insufficient_quota`, `daily limit`, `billing`), while short-lived per-minute rate limits (`rate limit`, `TPM`, `RPM`, `503`) keep `is_quota_exhausted = False`.
- **Ordered Fallback Chain (`scoring/providers.py` + `config.py`):**
  - New settings:
    - `scoring_rpm: int = 12` (default 12 RPM -> 5.0s spacing)
    - `scoring_min_interval_seconds: float = 0.0` (effective pacing interval = `max(scoring_min_interval_seconds, 60.0 / scoring_rpm)` when `scoring_rpm > 0`)
    - `scoring_fallback_chain: str = ""` (comma-separated `provider:model` entries, e.g. `gemini:gemini-2.5-flash,openai:gpt-4o-mini,ollama:llama3.1:8b`; when empty, resolves to `[(settings.scorer_provider, default_model_for_provider)]`)
    - `scoring_fallback_failure_threshold: int = 3` (consecutive transient 429/503 errors before advancing fallback index)
    - `scoring_default_cooldown_seconds: float = 60.0` (used when `429`/`503` omits `Retry-After`)
  - Resolver helper validates each entry's credentials without throwing if a secondary entry lacks an API key—instead recording non-secret availability status (`configured: bool`, `reason: str | None`) for `/api/v1/scoring/queue` and `/settings`.

### 4. DB-Backed Scoring Queue & In-Process Background Worker (`backend/src/outwall/worker/`)

- **Execution Model (Sync Threads + Deterministic Step Functions):**
  - Because SQLAlchemy sessions, ATS connectors (`PoliteHttpClient`), and LLM scorers (`httpx.Client`) in Outwall are synchronous, the background worker (`ScoringWorker`) and scheduler (`ExpeditionScheduler`) each run in a lightweight daemon `threading.Thread` woken via `threading.Event` and stopped cleanly during FastAPI lifespan teardown.
  - Both expose synchronous single-step methods (`ScoringWorker.run_once(now=...)` and `ExpeditionScheduler.tick(now=...)`) accepting injectable `clock_fn`, `sleep_fn`, `http_client`, and `notification_transports` so all tests execute deterministically with zero background thread timing flakiness.
  - `create_app(..., enable_background_workers: bool | None = None)` defaults to `settings.workers_enabled` (`True` in production, overridden to `False` in `TestClient` / unit tests unless explicitly testing lifespan worker startup).
- **Single-Flight Lease & Restart Recovery (`worker/leases.py` & `worker/queue.py`):**
  - Lease name `"scoring_worker"` with TTL `scoring_lease_ttl_seconds = 120`. Acquired via atomic conditional update/insert (`expires_at <= now OR owner_id == self.owner_id`).
  - On startup (and before claiming), `recover_stale_queue_items(now)` resets any `scoring_queue_items` in `in_flight` whose `locked_at < now - stale_ttl` back to `queued` (`locked_by = None`, `locked_at = None`).
  - `enqueue_jobs(session, user_id=..., job_ids=..., expedition_id=...)` looks up `(UserJobState, Job)` for `triage_status == "pending_flare"`, inserts missing `scoring_queue_items` with `priority_score = state.pre_score`, or resets `failed` rows back to `queued` when explicitly re-enqueued (never duplicating an existing `queued` or `in_flight` row).
- **Expedition Integration (`services/expedition.py`):**
  - Track `newly_unseen_ready_job_ids: list[str]` for jobs created during this expedition (`job_was_new == True`) that finish Stage-2 filtering with `triage_status == "pending_flare"`.
  - When `auto_score=True`, `scorer_provider != "manual_batch"` (or a credentialed automated fallback target exists), and the user has a Dossier, `POST /api/v1/expeditions` and scheduled runs automatically call `enqueue_jobs` with `newly_unseen_ready_job_ids`, set `queued_for_scoring = len(enqueued)`, and wake `ScoringWorker`.
- **Chunk Processing, Pacing, Cooldown & Fallback Loop (`worker/runner.py`):**
  1. Check `scoring_worker_state.paused`. If `True`, ensure `status = "paused"` and return.
  2. Respect `cooldown_until`: if `cooldown_until > now`, keep `status = "cooling_down"` and wait until `cooldown_until` (or wake event).
  3. Claim up to `scoring_chunk_size` (default 5) rows where `status == "queued"` and `(next_attempt_at IS NULL OR next_attempt_at <= now)`, joined to `UserJobState.triage_status == "pending_flare"`, ordered by `priority_score DESC, created_at ASC`.
  4. Enforce proactive RPM spacing (`elapsed < min_interval` -> sleep remainder via `sleep_fn`).
  5. Resolve current `(provider, model)` from `fallback_chain[fallback_index]`. Call `scorer.score_chunk(chunk_inputs, dossier_input)`.
  6. **On Success:** Persist evaluated states with `_persist_evaluated_state(...)` (preserving deterministic hard-rule Red Flare enforcement), mark claimed queue items `"completed"`, reset `consecutive_failures = 0`, increment `completed_in_run`, and invoke `dispatch_digest_for_user(...)` to notify on any newly scored unnotified Green (or configured threshold) roles.
  7. **On `ScorerTransientError` (`429` / `503` / timeout):**
     - Release claimed queue items back to `"queued"` (`locked_by = None`, `locked_at = None`).
     - Increment `consecutive_failures` and item `attempts`.
     - If `is_quota_exhausted` OR `consecutive_failures >= scoring_fallback_failure_threshold`:
       - Mark current target in short-lived per-target cooldown (e.g., 1h for daily quota exhaustion, `retry_after` for 503), advance `fallback_index` to the next credentialed target in `fallback_chain`, reset `consecutive_failures = 0`, and set `next_attempt_at = now` for immediate retry on the fallback target.
       - If ALL targets in the chain are exhausted/cooling down, set `worker_state.status = "cooling_down"`, `cooldown_until = min(target_cooldowns)`, and set `next_attempt_at = cooldown_until` on the items.
     - Otherwise (normal transient 429/503):
       - Compute `delay = retry_after_seconds or min(300.0, backoff_base * (2 ** min(attempts, 5)))` (clamped at least to `scoring_default_cooldown_seconds` on 429/503 when `Retry-After` is absent).
       - Set `worker_state.status = "cooling_down"`, `cooldown_until = now + delay`, and `item.next_attempt_at = now + delay`.
  8. **On Permanent `ScorerConfigError` / Non-Retryable Validation Error:**
     - If `ScorerConfigError` on primary target and a credentialed fallback exists, advance fallback; otherwise mark claimed items `"failed"` with `last_error` so remaining unrelated items or manual retry (`POST /api/v1/scoring/queue/retry-failed`) can recover cleanly.

### 5. Recurring Expedition Scheduler (`backend/src/outwall/worker/scheduler.py`)

- Uses `croniter` + `zoneinfo.ZoneInfo` (with `tzdata` dependency for slim Linux containers).
- Validates `cron_expression` via `croniter.is_valid(expr)` and strictly enforces 5-field expressions (`len(expr.split()) == 5`).
- Computes `next_run_at`: convert `now_utc` -> `local_dt = now_utc.astimezone(ZoneInfo(tz))`, advance via `croniter(expr, local_dt).get_next(datetime)`, and convert back to UTC (`next_local.astimezone(UTC)`), handling DST spring-forward/fall-back accurately.
- **Overlap Protection:**
  - Before starting a scheduled expedition, atomically set `running_lock_owner = self.owner_id`, `running_lock_acquired_at = now` WHERE `running_lock_owner IS NULL OR running_lock_acquired_at < now - lock_ttl`.
  - If 0 rows updated (another run is actively holding a fresh lock), update `last_status = "skipped_overlap"`, advance `next_run_at`, commit, and skip execution.
  - Execute `run_expedition(..., trigger_source="scheduled")`; if `schedule.auto_score`, enqueue ONLY `newly_unseen_ready_job_ids`; always release `running_lock_owner` in `finally` and advance `next_run_at`.
  - On startup, clear any `running_lock_owner` older than `schedule_lock_ttl_seconds` (default 1800s) and mark any orphaned `Expedition(trigger_source="scheduled", status="running")` as `"failed"`.

### 6. Digest Notification Adapters & Deduplication (`backend/src/outwall/notifications/`)

- **Environment-Only Configuration (`Settings`):**
  - `notify_webhook_url: str | None = None`
  - `notify_webhook_bearer_token: str | None = None`
  - `notify_ntfy_url: str | None = None` (e.g., `https://ntfy.sh/outwall-alerts`)
  - `notify_ntfy_token: str | None = None`
  - `notify_smtp_host: str | None = None`, `notify_smtp_port: int = 587`, `notify_smtp_username: str | None = None`, `notify_smtp_password: str | None = None`, `notify_smtp_from: str | None = None`, `notify_smtp_to: str | None = None`, `notify_smtp_use_tls: bool = True`
  - `public_url: str = "http://localhost:8000"` (used to link back to Scout HQ in digests)
- **Qualifying Query & Formatting:**
  - Query `UserJobState` for `user_id` where `triage_status == "scored"`, `notified_at IS NULL`, and `flare == "green"` (or `flare in ("green", "amber")` when `notify_min_flare == "amber"`), ordered by `ai_score DESC, pre_score DESC`.
  - If count == 0, return immediately with zero outbound calls.
  - Build a structured digest containing count, summary header, and per-role entries: `[FLARE · AI Score] Title @ Company — Territory — Salary vs. Floor (e.g., "CAD 220k–250k vs. CAD 190k floor" or "Salary unlisted (floor CAD 190k)") — Direct URL`.
- **Adapters & Atomic Deduplication:**
  - `WebhookAdapter` (JSON POST with optional Bearer header), `NtfyAdapter` (Markdown POST with `Title`, `Priority`, `Click`, optional Bearer token), `EmailSmtpAdapter` (`smtplib.SMTP` / `starttls` with injectable `smtp_factory` for offline unit tests).
  - Stamp `state.notified_at = now` on all included jobs **only if** at least one configured adapter succeeds (`any(r.ok for r in results)`). If zero adapters are configured, leave `notified_at` untouched (or only stamp when an adapter is actually configured and succeeds) so configuring a webhook later doesn't swallow alerts—and if all configured adapters fail, `notified_at` remains `NULL` for retry.
  - `POST /api/v1/notifications/test` invokes all configured adapters with a synthetic `[Outwall Test]` message and never queries or updates `user_job_states.notified_at`.

### 7. Single-Origin Static Serving & Docker Deployment

- **FastAPI Static SPA Serving (`backend/src/outwall/main.py`):**
  - New `OUTWALL_STATIC_DIR: Path | None = None` setting.
  - When `static_dir` is set and exists, mount `/assets` (when present) and register a catch-all `GET /{full_path:path}` route **after** all API and health routers:
    - If path starts with `api/`, `health`, `docs`, `redoc`, or `openapi.json`, raise `HTTPException(404)` so unknown API routes always return JSON `404`.
    - Resolve path safely inside `static_dir` (`resolve().is_relative_to(static_dir.resolve())`): if an existing file (`manifest.webmanifest`, `sw.js`, `icons/*.png`, `favicon.svg`), return `FileResponse`.
    - Otherwise return `FileResponse(static_dir / "index.html")` so React Router client routes (`/settings`, `/expeditions`, etc.) load cleanly on refresh.
- **Multi-Stage `Dockerfile` & `docker-compose.yml`:**
  - Stage 1 (`node:24-alpine`): `npm ci && npm run build` in `web/` producing `web/dist`.
  - Stage 2 (`python:3.12-slim`): install Typst static binary (`0.13.x`/`0.15.x` matching CI), install `backend/` + `psycopg[binary]`, copy `web/dist` -> `/app/static`, set `OUTWALL_STATIC_DIR=/app/static` and `OUTWALL_DATABASE_URL=sqlite+pysqlite:////app/data/outwall.db`.
  - Entrypoint script runs `alembic -c /app/backend/alembic.ini upgrade head` then `exec uvicorn outwall.main:app --host 0.0.0.0 --port 8000 --workers 1` (`--workers 1` guarantees single-process in-process worker + clean `SIGTERM` propagation).
  - `docker-compose.yml`: default `outwall` service on port `8000` mounting `./data:/app/data` and reading `.env`; optional `postgres` profile (`postgres:16-alpine`) + `DATABASE_URL` override for VPS PostgreSQL deployments.

### 8. Frontend Architecture (`web/`)

- **Navigation & Routes:** Add `Settings` (`SlidersHorizontal` / `Settings` icon) to `NAV_ITEMS` in `AppShell.tsx` (`grid-cols-5` on mobile bottom bar) and `/settings` route in `App.tsx`.
- **Typed API & Hooks (`web/src/api/`):** Regenerate `docs/openapi.json` and `web/src/api/generated.ts`; add `getSchedule`, `updateSchedule`, `getScoringQueue`, `scoreAllPending`, `pauseScoringQueue`, `resumeScoringQueue`, `retryFailedScoringQueue`, `sendTestNotification` and corresponding TanStack Query hooks.
- **Live Queue Banner & Streaming Feed (`ScoringQueueBanner.tsx` & `AppShell.tsx`):**
  - Poll `GET /api/v1/scoring/queue` every `2500ms` while `queued_count > 0 || in_flight_count > 0 || status === "running" || status === "cooling_down"`.
  - Track previous `completed_in_run` in a ref: whenever `completed_in_run` advances, invalidate `["jobs"]`, `["jobDetail"]`, and `["expeditions"]` so newly scored Green/Amber/Red Flares stream directly into the Flare Feed without manual refresh.
  - Render Pause / Resume / Retry Failed controls and cooldown countdown (`cooldown_until` + active `provider:model`).
- **Settings View (`web/src/features/settings/SettingsPage.tsx`):**
  - Schedule form: `enabled` switch, quick cron presets (`Daily 8:00 AM`, `Every 6 hours`, `Weekdays 8:30 AM`) + editable 5-field cron input, IANA timezone selector/input (seeded with common North American + UTC zones plus custom IANA input), company scope selector, `max_batch`, `auto_score`, `notify_enabled`, `notify_min_flare` (`green` vs `amber`), plus `next_run_at` and `last_status` readouts.
  - Read-only Notification Channels & Scoring Pipeline cards showing `.env` channel status (`webhook`, `ntfy`, `email` configured/not configured—never secrets), active fallback chain summary, and `"Send Test Notification"` button displaying per-channel delivery results.

### 9. Failure Modes & Idempotency Guarantees

- **Duplicate `"Score All Pending"` clicks:** `enqueue_jobs` relies on `UniqueConstraint("user_id", "job_id")`; repeated `POST /api/v1/scoring/score-all` calls return `202 Accepted` idempotently without duplicating queue rows.
- **Worker crash or container restart mid-chunk:** Stale `in_flight` rows older than `stale_ttl` reset to `queued` on startup, expired `worker_leases` are reclaimed, and persisted `paused=True` remains honored.
- **All providers rate-limited or daily quota exhausted:** Worker enters `cooling_down` until earliest `cooldown_until` instead of dropping jobs or marking them `failed`.
- **Overlapping scheduled expedition:** `user_schedules.running_lock_owner` blocks concurrent runs, logs `last_status = "skipped_overlap"`, and advances `next_run_at`.
- **Notification outage:** `notified_at` stays `NULL` if all configured adapters fail, ensuring automatic retry after the next batch without double-notifying previously delivered jobs.
- **Multi-user isolation:** All queue, worker state, schedule, and job notification queries filter strictly by `user_id == current_user_id`.

## Risks / Trade-offs

- **Single Uvicorn worker constraint for in-process threads:** Running `--workers > 1` would spawn duplicate background threads per worker. → **Mitigation:** Enforce single-flight DB `worker_leases` and `user_schedules.running_lock_owner` so even accidental multi-worker launches never double-score or double-run expeditions, and set `--workers 1` in `Dockerfile`.
- **SQLite write contention during concurrent ingestion + background scoring:** Heavy parallel detail fetches and chunk writes could collide in SQLite. → **Mitigation:** Enable SQLite `WAL` mode + `busy_timeout=5000`, keep transactions short (commit per chunk), and support PostgreSQL seamlessly via `DATABASE_URL`.
- **IANA timezone data in slim Linux containers:** Minimal `python:3.12-slim` images may lack OS `/usr/share/zoneinfo`. → **Mitigation:** Add `tzdata` to `backend/pyproject.toml` so Python's `zoneinfo.ZoneInfo` always has up-to-date IANA DST rules everywhere.

## Migration / Rollout Plan

1. Add dependencies (`croniter`, `tzdata`, `psycopg[binary]`), settings, SQLite WAL pragmas, new ORM models, and Alembic migration `0005_scheduled_expeditions.py`; verify `make migrate-check`.
2. Implement scorer `Retry-After`/quota classification + fallback chain, DB scoring queue + worker, recurring scheduler, and digest notification adapters.
3. Add new REST routes + single-origin `OUTWALL_STATIC_DIR` serving, regenerate `docs/openapi.json`, and add `Dockerfile` + `docker-compose.yml` + `.env.example`.
4. Add offline backend tests (`test_scoring_queue.py`, `test_scheduler.py`, `test_notifications.py`, `test_static_serving.py`), update `test_schema_and_seed.py` & `test_scoring_engine.py`, and verify `make check`.
5. Regenerate `web/src/api/generated.ts`, build `SettingsPage`, `ScoringQueueBanner`, and `AppShell`/`ExpeditionsPage` updates, write Vitest + Playwright offline tests, and verify `make web-check`.
