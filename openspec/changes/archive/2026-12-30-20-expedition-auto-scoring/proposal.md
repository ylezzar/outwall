# Proposal

## Why

Users routinely have to click **Score All Pending** manually after an expedition completes because three compounding bugs prevent expeditions from finishing background scoring automatically:

1. `run_expedition()` in `backend/src/outwall/services/expedition.py` only adds jobs to `out_newly_unseen_ready_ids` when `job.id in newly_unseen_job_ids` (i.e., the `jobs` row was inserted for the first time during that exact run). Whenever a job already exists in `jobs` before becoming `pending_flare`—commonly due to the global `max_batch` (default `50`) detail-fetch cap overflowing across companies, transient `fetch_detail()` errors (rate limits, circuit breaker, or timeouts) on an earlier run, territory/filter/posting updates, or previously unqueued `pending_flare` rows—expedition auto-enqueue silently skips it.
2. `ScoringWorker._handle_validation_failure()` in `backend/src/outwall/worker/runner.py` only retries unscored items when `len(claimed) > 1 and next_attempts < 3`, so single-item chunks (`len(claimed) == 1`) fail permanently on their first `ScorerValidationError` with zero retries. Meanwhile `enqueue_jobs()` in `backend/src/outwall/worker/queue.py` re-queues `failed` or `completed` items without resetting `attempts = 0`.
3. `useTriggerExpedition()` in `web/src/api/queries.ts` invalidates `expeditions`, `companies`, and `jobs`, but omits `queryKeys.scoringQueue`. Because `useScoringQueue()` polls every 30 seconds when idle, `ScoringQueueBanner` and the sidebar `Scoring Active` pill stay hidden right after an expedition completes, making it look like nothing is scoring even when jobs were queued.

In a local production backup snapshot (`data/backups/outwall-docker-2026-12-17.db`), 70 of 121 completed queue items (58%) had to be queued via manual **Score All Pending**, with runs showing `ready=58, queued=32`, `ready=34, queued=0`, `ready=13, queued=0`, and `ready=42, queued=18`, plus `failed_in_run = 20`.

## What Changes

Introduce **20-expedition-auto-scoring**—a cohesive backend + Web UI slice that ensures expeditions automatically enqueue ready jobs, hardens single-item validation retries and attempt budgets, and refreshes live queue UI immediately after launching an expedition, with zero breaking API, database schema, or dependency changes:

- **Ready-job tracking in `run_expedition()` (`backend/src/outwall/services/expedition.py`):** Track both:
  - `out_ready_for_flare_ids`: all jobs finishing Stage-2 evaluation as `pending_flare` in the run (already excludes `scored`, `saved`, `applied`, and `dismissed` via `_PRESERVED_TRIAGE_STATUSES`).
  - `out_newly_ready_ids`: jobs whose `UserJobState.triage_status` transitioned into `pending_flare` from `None` or a non-`pending_flare` status (`filtered_location`, `filtered_keywords`, `filtered_salary`), capturing both brand-new unseen jobs and previously deferred `max_batch` / retried-detail / newly-matched jobs.
  - Keep `out_newly_unseen_ready_ids` as an optional backward-compatible parameter if callers supply it.
- **Manual vs. scheduled auto-enqueue policy (`backend/src/outwall/api/routes_expeditions.py`, `backend/src/outwall/worker/scheduler.py`, `backend/src/outwall/worker/queue.py`):**
  - Add `include_failed: bool = True` to `enqueue_jobs()` (preserving existing `score-all` behavior) and reset `existing.attempts = 0` whenever transitioning a `failed` or `completed` row back to `queued`.
  - Manual expeditions (`POST /api/v1/expeditions` with `auto_score=True`): call `enqueue_jobs(..., job_ids=ready_for_flare_ids, include_failed=False)` so every unqueued `ready_for_flare` job touched by the run is auto-enqueued without duplicating active rows or silently re-looping previously `failed` items.
  - Scheduled expeditions (`ExpeditionScheduler.tick` with `auto_score=True`): call `enqueue_jobs(..., job_ids=newly_ready_ids, include_failed=False)` so brand-new jobs and previously deferred/retried-detail jobs that just resolved into `pending_flare` are auto-enqueued without sweeping untouched pre-existing `pending_flare` backlogs or looping `failed` items.
- **Single-item validation failure retry hardening (`backend/src/outwall/worker/runner.py`):** Update `_handle_validation_failure()` to re-queue unscored items whenever `next_attempts < 3` even when `len(claimed) == 1`, applying adaptive chunk halving when `len(claimed) > 1` and short exponential backoff (`scoring_backoff_base_seconds * (2 ** (next_attempts - 1))`) when `len(claimed) == 1`.
- **Immediate Web UI scoring queue refresh (`web/src/api/queries.ts`):** Invalidate `queryKeys.scoringQueue` inside `useTriggerExpedition.onSuccess` so `ScoringQueueBanner` and the sidebar `Scoring Active` pill appear immediately after launching an expedition.

## In-Scope

- `backend/src/outwall/services/expedition.py` (`out_ready_for_flare_ids` and `out_newly_ready_ids` tracking, retaining optional `out_newly_unseen_ready_ids`).
- `backend/src/outwall/worker/queue.py` (`include_failed: bool = True` on `enqueue_jobs()` and `attempts = 0` reset when re-queuing `failed` or `completed` rows).
- `backend/src/outwall/worker/runner.py` (retry solo-chunk `ScorerValidationError` items up to 3 total attempts with exponential backoff).
- `backend/src/outwall/api/routes_expeditions.py` (enqueue `ready_for_flare_ids` with `include_failed=False` on manual expeditions).
- `backend/src/outwall/worker/scheduler.py` (enqueue `newly_ready_ids` with `include_failed=False` on scheduled expeditions).
- `web/src/api/queries.ts` (invalidate `queryKeys.scoringQueue` in `useTriggerExpedition.onSuccess`).
- Offline fixture tests in `backend/tests/test_scoring_queue.py`, `backend/tests/test_scheduler.py`, and `web/src/features/expeditions/ExpeditionsPage.test.tsx`, wired into `make check`, `make web-check`, and `.github/workflows/ci.yml`.

## Out-of-Scope

- Database schema changes or Alembic migrations (no new tables or columns required).
- OpenAPI schema or generated client DTO changes (`docs/openapi.json`, `web/src/api/generated.ts`, and Apple SwiftUI generated models remain unchanged; Apple's `ExpeditionViewModel.launchExpedition()` already calls `refreshQueue()`).
- Changes to `max_batch` pagination semantics, per-company refresh cooldowns, or ATS connector fetch logic.
- New Python, npm, or SwiftPM dependencies.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `background-scoring-queue`: auto-enqueue all unqueued `ready_for_flare` jobs produced by manual expeditions (without re-looping `failed` items), retry single-item `ScorerValidationError` chunks up to 3 attempts with backoff, and reset `attempts = 0` when re-queuing `failed` or `completed` rows.
- `scheduled-expeditions`: auto-enqueue all jobs that newly transition into `pending_flare` during a scheduled run (including previously seen jobs deferred by `max_batch` or earlier detail-fetch errors) while leaving untouched pre-existing `pending_flare` backlogs and `failed` queue items alone.
- `expedition-api`: update `POST /api/v1/expeditions` auto-enqueue contract so manual expeditions enqueue all unqueued `ready_for_flare` jobs touched by the run (not only `new_unseen`) while preserving `queued_for_scoring == 0` under `manual_batch` or missing Dossier.
- `scout-hq-web-app`: require immediate `scoringQueue` cache invalidation after `POST /api/v1/expeditions` completes so live queue UI appears without waiting for the 30-second idle poll interval.

## Impact

- **Backend:** `backend/src/outwall/services/expedition.py`, `backend/src/outwall/worker/queue.py`, `backend/src/outwall/worker/runner.py`, `backend/src/outwall/api/routes_expeditions.py`, `backend/src/outwall/worker/scheduler.py`, and tests `backend/tests/test_scoring_queue.py`, `backend/tests/test_scheduler.py`.
- **Web:** `web/src/api/queries.ts` and `web/src/features/expeditions/ExpeditionsPage.test.tsx`.
- **APIs / Database / Clients:** zero breaking changes to REST schemas, SQLite/PostgreSQL tables, Alembic revisions, `docs/openapi.json`, or Apple SwiftUI client code.
- **Dependencies:** zero new dependencies.
