# Tasks

## 1. Expedition Ready-Job Tracking

- [x] 1.1 Update `run_expedition()` in `backend/src/outwall/services/expedition.py` to accept optional `out_ready_for_flare_ids: list[str] | None = None` and `out_newly_ready_ids: list[str] | None = None` (keeping `out_newly_unseen_ready_ids` for backward compatibility).
- [x] 1.2 Capture `prev_triage_status = user_state.triage_status if user_state is not None else None` before mutating or inserting `UserJobState` in `candidates_for_full_eval`, appending deduplicated `job.id` values to `out_ready_for_flare_ids` for all `pending_flare` results and to `out_newly_ready_ids` when `prev_triage_status != "pending_flare"`.

## 2. Queue Enqueue & Worker Validation Retry Hardening

- [x] 2.1 Update `enqueue_jobs()` in `backend/src/outwall/worker/queue.py` to add `include_failed: bool = True`, skip re-queuing `failed` items when `include_failed=False`, and reset `existing.attempts = 0` alongside `next_attempt_at`, `locked_by`, `locked_at`, and `last_error` whenever transitioning a `failed` or `completed` row back to `queued`.
- [x] 2.2 Update `ScoringWorker._handle_validation_failure()` in `backend/src/outwall/worker/runner.py` to retry unscored items whenever `next_attempts < 3` even when `len(claimed) == 1`: preserve adaptive chunk halving with `next_attempt_at = now` for `len(claimed) > 1`, apply exponential backoff `scoring_backoff_base_seconds * (2 ** (next_attempts - 1))` for `len(claimed) == 1` (clearing `_next_chunk_size_override`), and transition items to `failed` when `next_attempts >= 3`.

## 3. Manual Expedition & Scheduler Auto-Enqueue Wiring

- [x] 3.1 Update `trigger_expedition()` in `backend/src/outwall/api/routes_expeditions.py` to collect `ready_for_flare_ids` via `out_ready_for_flare_ids` and call `enqueue_jobs(..., job_ids=ready_for_flare_ids, expedition_id=exp.id, include_failed=False)` when `req.auto_score`, a Dossier, and a credentialed fallback target exist, waking the worker when `queued > 0`.
- [x] 3.2 Update `ExpeditionScheduler.tick()` in `backend/src/outwall/worker/scheduler.py` to collect `newly_ready_ids` via `out_newly_ready_ids` and call `enqueue_jobs(..., job_ids=newly_ready_ids, expedition_id=exp.id, now=ref, include_failed=False)` when `sched.auto_score`, a Dossier, and a credentialed fallback target exist, waking the worker when `queued_count > 0`.

## 4. Web UI Immediate Scoring Queue Refresh

- [x] 4.1 Invalidate `queryKeys.scoringQueue` inside `useTriggerExpedition().onSuccess` in `web/src/api/queries.ts` so `ScoringQueueBanner` and the sidebar `Scoring Active` indicator refresh immediately when `POST /api/v1/expeditions` completes.

## 5. Offline Fixture Tests & CI Verification

- [x] 5.1 Extend `backend/tests/test_scoring_queue.py` with offline mocked-transport tests covering: manual expedition auto-enqueuing deferred/retried-detail and previously unqueued `pending_flare` jobs while skipping `failed` rows (`include_failed=False`) and preserving `queued_for_scoring == 0` under `manual_batch` or missing Dossier; `enqueue_jobs()` / `score-all` resetting `attempts = 0` on re-queued `failed` and `completed` rows; and solo-chunk `ScorerValidationError` retrying with `next_attempt_at` backoff on attempts 1 and 2, succeeding on attempt 3, and failing permanently after 3 failed attempts.
- [x] 5.2 Extend `backend/tests/test_scheduler.py` with an offline mocked-transport test verifying that a previously seen job transitioning from `filtered_location` / `filtered_keywords` to `pending_flare` on scheduled Run 2 is auto-enqueued, while untouched pre-existing `pending_flare` backlogs and `failed` queue rows remain unqueued.
- [x] 5.3 Extend `web/src/features/expeditions/ExpeditionsPage.test.tsx` to assert that `GET /api/v1/scoring/queue` is immediately refetched after `POST /api/v1/expeditions` completes.
- [x] 5.4 Confirm all updated tests are executed automatically by `Makefile` (`make check`, `make web-check`) and `.github/workflows/ci.yml`, and run `make check` and `make web-check` locally with zero live network calls.
