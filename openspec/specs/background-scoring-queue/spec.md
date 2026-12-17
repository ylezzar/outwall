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
When an automated scorer and Dossier are configured, launching an expedition SHALL automatically enqueue newly unseen `ready_for_flare` jobs; a non-blocking backlog drain action (`score-all`) SHALL enqueue all `pending_flare` jobs for the active user and process the queue in `pre_score DESC` order until zero queued items remain.

#### Scenario: Manual expedition auto-enqueues newly unseen ready jobs
- **WHEN** an expedition runs with `auto_score: true`, an automated scorer (`gemini`, `openai`, `anthropic`, or `ollama`), and a configured user Dossier
- **THEN** newly unseen `ready_for_flare` jobs MUST be enqueued into `scoring_queue_items` with `queued_for_scoring` matching the newly enqueued count, while `manual_batch` or a missing Dossier leaves `queued_for_scoring == 0`

#### Scenario: Score-all drains the entire pending_flare backlog in pre_score order
- **WHEN** a user has 12 `pending_flare` jobs with varying `pre_score` values and triggers `score-all`
- **THEN** the worker MUST claim and score queued items strictly in `pre_score` descending order across chunks until 0 `queued` or `in_flight` items remain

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
