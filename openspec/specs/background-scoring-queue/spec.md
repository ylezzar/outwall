# background-scoring-queue Specification

## Purpose

Provide a durable, database-backed asynchronous Flare scoring queue and in-process background worker supporting SQLite WAL and PostgreSQL without external brokers, with proactive RPM pacing, Retry-After cooldown recovery, ordered provider/model fallback, single-flight locking, and clean restart recovery.

## Requirements

### Requirement: DB-Backed Queue and SQLite WAL / PostgreSQL Compatibility
The system SHALL persist scoring queue items (`scoring_queue_items` scoped per `(user_id, job_id)`), per-user worker state (`scoring_worker_state`), and single-flight coordination leases (`worker_leases`) in SQLite (with `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, and `PRAGMA foreign_keys=ON`) or PostgreSQL without requiring Redis, Celery, or external brokers.

#### Scenario: Concurrent API reads and worker writes succeed under SQLite WAL
- **WHEN** the background scoring worker writes scored job states while API clients concurrently query `GET /api/v1/jobs` and `GET /api/v1/scoring/queue` against SQLite
- **THEN** SQLite WAL mode and busy timeout MUST allow concurrent reads and serialized writes without `database is locked` errors

#### Scenario: Enqueueing duplicate user-job pairs is idempotent
- **WHEN** the same `(user_id, job_id)` is enqueued multiple times while an item is already `queued` or `in_flight`
- **THEN** the queue MUST preserve a single active row for `(user_id, job_id)` without creating duplicate scoring work

### Requirement: Auto-Enqueue on Expedition Completion and Full-Backlog Drain
When an automated scorer and Dossier are configured, manual expeditions with `auto_score: true` SHALL auto-enqueue all unqueued `ready_for_flare` jobs produced by the run without duplicating active rows or re-queuing `failed` items. A non-blocking `score-all` action SHALL enqueue all `pending_flare` jobs (including `failed` rows) and drain them in `pre_score DESC` order until zero queued items remain.

#### Scenario: Manual expedition auto-enqueues newly unseen ready jobs
- **WHEN** an expedition runs with `auto_score: true`, an automated scorer (`gemini`, `openai`, `anthropic`, or `ollama`), and a configured user Dossier
- **THEN** newly unseen `ready_for_flare` jobs MUST be enqueued into `scoring_queue_items` with `queued_for_scoring` matching the newly enqueued count, while `manual_batch` or a missing Dossier leaves `queued_for_scoring == 0`

#### Scenario: Manual expedition auto-enqueues all unqueued ready_for_flare jobs touched by the run
- **WHEN** a manual expedition runs with `auto_score: true`, an automated scorer, and a configured user Dossier, producing `ready_for_flare` jobs that include a brand-new unseen job, a previously seen job whose detail fetch was deferred or failed earlier, and a previously unqueued `pending_flare` job
- **THEN** all three unqueued `ready_for_flare` jobs MUST be enqueued into `scoring_queue_items` with `queued_for_scoring` matching the newly enqueued count, already `queued`/`in_flight` rows MUST NOT be duplicated, and any existing `failed` queue row MUST remain `failed` for explicit retry

#### Scenario: Score-all drains the entire pending_flare backlog in pre_score order
- **WHEN** a user has 12 `pending_flare` jobs with varying `pre_score` values (including a previously `failed` queue item) and triggers `score-all`
- **THEN** the queue MUST re-queue the `failed` item with `attempts == 0` and claim and score queued items strictly in `pre_score` descending order across chunks until 0 `queued` or `in_flight` items remain

### Requirement: Proactive RPM Pacing and Retry-After Cooldown Recovery
Before dispatching each LLM chunk request, the worker SHALL enforce configured RPM and minimum-interval pacing; on transient HTTP `429` or `503` responses, the worker SHALL parse `Retry-After` headers, return claimed items to `queued` with `next_attempt_at`, enter `cooling_down` with `cooldown_until`, and resume automatically after cooldown without aborting the queue.

#### Scenario: Proactive RPM pacing spaces consecutive chunk requests
- **WHEN** `scoring_rpm` is configured to `12` (minimum `5.0s` interval) and two chunks are queued
- **THEN** the worker MUST enforce at least `5.0s` between chunk dispatch timestamps using the configured clock/sleep hook

#### Scenario: HTTP 429 with Retry-After enters cooldown and recovers automatically
- **WHEN** the scorer receives HTTP `429` with `Retry-After: 45` on a queued chunk
- **THEN** the worker MUST transition `scoring_worker_state.status` to `"cooling_down"` with `cooldown_until = now + 45s`, release the chunk back to `"queued"` with `next_attempt_at = now + 45s`, and successfully score and complete those items once `now >= cooldown_until`

### Requirement: Ordered Model and Provider Fallback Chain
The worker SHALL evaluate an ordered fallback chain of `provider:model` targets (`OUTWALL_SCORING_FALLBACK_CHAIN`), automatically failing over to the next credentialed target when the active target hits daily quota exhaustion or consecutive `429`/`503` failures exceeding the configured threshold, and persisting the active `scoring_provider` and `scoring_model` on each scored job.

#### Scenario: Daily quota exhaustion fails over to secondary model or provider
- **WHEN** the primary target (`gemini:gemini-2.5-flash`) returns a quota-exhausted `429` (`RESOURCE_EXHAUSTED`) and a secondary target (`openai:gpt-4o-mini`) has valid credentials
- **THEN** the worker MUST switch to `openai:gpt-4o-mini`, score the pending chunk without losing queued jobs, and record `scoring_provider = "openai"` and `scoring_model = "gpt-4o-mini"` on the persisted `UserJobState` rows

#### Scenario: Sustained 503 failures trigger fallback and wait if all targets cool down
- **WHEN** the primary target exceeds the consecutive transient failure threshold with HTTP `503`
- **THEN** the worker MUST advance to the next credentialed target in the chain, or transition to `"cooling_down"` until the earliest target cooldown expires if all targets are temporarily unavailable

### Requirement: Single-Flight Locking, Pause/Resume, and Restart Recovery
The worker SHALL acquire an atomic single-flight lease in `worker_leases` so two worker instances cannot process the queue concurrently, honor persisted `paused` controls without dropping queued work, and recover stale `in_flight` queue items back to `queued` on startup.

#### Scenario: Competing worker skips execution when lease is held
- **WHEN** Worker A holds an unexpired `worker_leases` row for the scoring queue and Worker B attempts a scoring cycle
- **THEN** Worker B MUST decline execution without claiming or scoring any items until Worker A releases or expires the lease

#### Scenario: Pausing and restarting recovers in-flight items without losing jobs
- **WHEN** items are left in `in_flight` past the stale lock TTL after an unexpected shutdown, or the user pauses the queue via pause control
- **THEN** startup recovery MUST reset stale `in_flight` items back to `queued`, and a paused worker MUST keep `paused == true` across restarts without starting new chunks until explicitly resumed

### Requirement: Single-Item Validation Failure Retry and Attempt Budget Reset
The background scoring worker SHALL retry unscored items from structured-output validation errors up to 3 total attempts even when a chunk contains a single item, using bounded exponential backoff for single-item retries, and SHALL reset `attempts` to `0` whenever a previously `failed` or `completed` queue item is explicitly re-enqueued.

#### Scenario: Single-item chunk validation error retries up to 3 attempts with backoff
- **WHEN** a chunk containing 1 job receives a `ScorerValidationError` on attempts 1 and 2 and succeeds on attempt 3
- **THEN** the worker MUST re-queue the item after attempt 1 and attempt 2 with a future `next_attempt_at` backoff (rather than marking it `failed` on attempt 1) and complete it on attempt 3; if validation still fails on attempt 3, the item MUST transition to `failed`

#### Scenario: Re-enqueuing a failed or completed item resets attempts to zero
- **WHEN** an existing `scoring_queue_items` row in `failed` or `completed` status with `attempts >= 1` is re-enqueued via `score-all` (or a `completed` row whose job re-entered `pending_flare` is re-enqueued by an expedition)
- **THEN** the queue MUST transition the row back to `queued` with `attempts == 0`, `next_attempt_at == null`, `locked_by == null`, `locked_at == null`, and `last_error == null`
