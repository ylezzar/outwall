# Design

## Context

See [proposal.md](./proposal.md) for root causes and motivation, and `specs/` for the updated behavioral requirements across `background-scoring-queue`, `scheduled-expeditions`, `expedition-api`, and `scout-hq-web-app`.

Slice 5 (`05-scheduled-expeditions`) introduced `scoring_queue_items`, `scoring_worker_state`, `worker_leases`, `ScoringWorker`, `ExpeditionScheduler`, and `ScoringQueueBanner`. All pieces already exist in-process with SQLite WAL / PostgreSQL compatibility and zero external brokers. This change fixes the exact handoff gaps between `run_expedition()`, `enqueue_jobs()`, `ScoringWorker._handle_validation_failure()`, and the Web client's React Query cache invalidation without altering the database schema or OpenAPI contract.

## Goals / Non-Goals

**Goals:**
- Ensure every unqueued `ready_for_flare` job produced by a manual expedition is auto-enqueued when `auto_score=True`, an automated scorer is configured, and a Dossier exists.
- Ensure scheduled expeditions auto-enqueue every job that newly transitions into `pending_flare` during that run—including previously seen catalog rows whose details were deferred by `max_batch`, failed transiently, or newly matched updated filters/territories—without sweeping untouched pre-existing `pending_flare` backlogs.
- Prevent automatic expedition runs from silently re-looping `failed` queue items, while giving explicit `score-all` and `completed`-row re-enqueues a clean `attempts = 0` budget.
- Retry single-item `ScorerValidationError` chunks up to 3 total attempts with bounded exponential backoff instead of failing permanently on attempt 1.
- Surface live queue progress immediately in Scout HQ Web after launching an expedition.

**Non-Goals:**
- Any database schema change, Alembic migration, or OpenAPI / generated TypeScript / Swift client DTO change.
- Changing `max_batch` pagination behavior, per-company refresh cooldowns, or ATS connector fetch logic.
- Modifying Apple SwiftUI client code (`ExpeditionViewModel.launchExpedition()` already calls `await refreshQueue()`).

## Decisions

### 1. Shared Ingestion vs. User-Scoped Data Boundary

No tables or columns are added or modified. All changes honor the existing boundary:

- **Shared Ingestion & Coordination Tables (read/updated via existing columns only):**
  - `companies`, `jobs` (shared catalog; existing rows are preserved and updated on subsequent runs).
  - `expeditions` (`stats_json.queued_for_scoring` continues to record the newly enqueued count for the run).
  - `worker_leases` (unchanged single-flight lease coordination).
- **User-Scoped Tables (`user_id` FK -> `users.id` ON DELETE CASCADE):**
  - `user_job_states` (queried and updated strictly for `user_id`; `_PRESERVED_TRIAGE_STATUSES = {"saved", "applied", "dismissed", "scored"}` continues to prevent overwriting triaged or already-scored roles).
  - `scoring_queue_items` (unique on `(user_id, job_id)`; strictly scoped by `user_id` during enqueue, claim, and retry).
  - `scoring_worker_state` and `user_schedules` (unchanged schema, strictly scoped by `user_id`).

### 2. Distinct Ready-Job Lists in `run_expedition()`

In `backend/src/outwall/services/expedition.py`:
- Keep the existing optional `out_newly_unseen_ready_ids: list[str] | None = None` parameter for backward compatibility with any caller that still passes it.
- Add two optional output list parameters:
  - `out_ready_for_flare_ids: list[str] | None = None`: populated (deduplicated) for every job in `candidates_for_full_eval` whose Stage-2 verdict is `triage_status == "pending_flare"`. Because `_PRESERVED_TRIAGE_STATUSES` (`saved`, `applied`, `dismissed`, `scored`) skips preserved rows before `candidates_for_full_eval`, this list never contains already-scored or user-triaged jobs.
  - `out_newly_ready_ids: list[str] | None = None`: populated (deduplicated) for every job whose Stage-2 verdict is `triage_status == "pending_flare"` AND whose prior `UserJobState.triage_status` (captured as `prev_triage_status = user_state.triage_status if user_state is not None else None` right before mutating/creating `user_state`) was not `"pending_flare"`.
- This cleanly captures:
  - Brand-new unseen jobs (`prev_triage_status is None`),
  - Previously deferred `max_batch` / retried-detail jobs (`prev_triage_status in {"filtered_location", "filtered_keywords", "filtered_salary"}`),
  - Territory or filter-update promotions into `pending_flare`.

Alternative considered: reusing `out_newly_unseen_ready_ids` for both manual and scheduled runs. Rejected because its name is misleading once non-unseen transitions are included, and manual vs. scheduled runs intentionally differ on whether already-existing unqueued `pending_flare` rows touched by the run should be swept.

### 3. `enqueue_jobs()` `include_failed` Policy and `attempts` Reset

In `backend/src/outwall/worker/queue.py`:
- Add keyword argument `include_failed: bool = True` to `enqueue_jobs()`.
  - Default `True` preserves existing `enqueue_all_pending()` (`POST /api/v1/scoring/score-all`) semantics so users can explicitly drain failed items too.
  - When `existing.status == "completed"` OR (`include_failed and existing.status == "failed"`), reset:
    - `existing.status = "queued"`
    - `existing.attempts = 0`
    - `existing.next_attempt_at = None`
    - `existing.locked_by = None`
    - `existing.locked_at = None`
    - `existing.last_error = None`
    - `existing.priority_score = job_state.pre_score`
    - `existing.expedition_id = expedition_id or existing.expedition_id`
    - `existing.updated_at = ref`
    - Increment `enqueued`.
  - When `existing.status == "failed"` and `include_failed=False`, leave the row untouched and do not increment `enqueued`.
  - When `existing.status in {"queued", "in_flight"}`, leave the row untouched (idempotent, no duplicates).

### 4. Manual vs. Scheduled Auto-Enqueue Call Sites

- **Manual expeditions (`backend/src/outwall/api/routes_expeditions.py`):**
  - Collect `ready_for_flare_ids: list[str] = []` via `out_ready_for_flare_ids`.
  - When `req.auto_score`, `ready_for_flare_ids`, dossier exists, and `configured_fallback_targets(settings)` is non-empty, call `enqueue_jobs(db, user_id=user_id, job_ids=ready_for_flare_ids, expedition_id=exp.id, include_failed=False)`.
  - Store `updated_stats["queued_for_scoring"] = queued`, commit, refresh, and call `worker.wake()` if `queued > 0 and worker is not None`.
- **Scheduled expeditions (`backend/src/outwall/worker/scheduler.py`):**
  - Collect `newly_ready_ids: list[str] = []` via `out_newly_ready_ids`.
  - When `sched.auto_score`, `newly_ready_ids`, dossier exists, and `configured_fallback_targets(self._settings)` is non-empty, call `enqueue_jobs(session, user_id=sched.user_id, job_ids=newly_ready_ids, expedition_id=exp.id, now=ref, include_failed=False)`.
  - Store `updated_stats["queued_for_scoring"] = queued_count` and wake `self._scoring_worker` if `queued_count > 0`.

### 5. Solo-Chunk `ScorerValidationError` Retry with Backoff

In `backend/src/outwall/worker/runner.py` (`_handle_validation_failure`):
- Currently:
  - `if len(claimed) > 1 and next_attempts < 3:` re-queues unscored items, otherwise marks them `failed`.
- Updated logic:
  - Remove `len(claimed) > 1` from the retry eligibility check so any unscored item with `next_attempts < 3` is re-queued (`item.status = "queued"`).
  - When `len(claimed) > 1`: keep existing adaptive chunk halving (`self._next_chunk_size_override = 1 if len(unscored) == 1 else max(1, len(unscored) // 2)`) and `item.next_attempt_at = now` for immediate split retry.
  - When `len(claimed) == 1`: compute `delay = max(0.0, self._settings.scoring_backoff_base_seconds * (2 ** (next_attempts - 1)))` (`1s` after attempt 1, `2s` after attempt 2 with default `1.0s`; `0s` in tests overriding `backoff_base=0.0`), set `item.next_attempt_at = now + timedelta(seconds=delay)` (or `now` if `delay == 0`), and clear `self._next_chunk_size_override = None`.
  - When `next_attempts >= 3`: mark `item.status = "failed"`, `item.next_attempt_at = None`, and increment `ws.failed_in_run`.
- Note: Existing multi-item partial-salvage tests still pass because salvaging from a 3-job chunk keeps `len(claimed) == 3 > 1` and splits the remaining 1 omitted job into a solo chunk with `next_attempt_at = now` and `attempts == 1`, which now gets a fair retry budget up to attempt 3 if that solo retry also hits a validation error.

### 6. Immediate Web UI Scoring Queue Refresh

In `web/src/api/queries.ts`:
- Inside `useTriggerExpedition().onSuccess`, add `void qc.invalidateQueries({ queryKey: queryKeys.scoringQueue });` alongside the existing invalidations for `expeditions`, `companies`, and `jobsRoot`.
- As soon as `POST /api/v1/expeditions` returns, React Query immediately refetches `GET /api/v1/scoring/queue`. If jobs were queued, `useScoringQueue`'s adaptive `refetchInterval` switches immediately from `30_000ms` to `2_500ms`, rendering `ScoringQueueBanner` and the `AppShell` active pill right away and streaming finished scores into the Flare Feed.

## Failure Modes & Idempotency Guarantees

- **Duplicate expedition launches or repeated enqueue calls:** `scoring_queue_items` enforces `UniqueConstraint("user_id", "job_id")`. Calling `enqueue_jobs()` on already `queued` or `in_flight` rows is a strict no-op and never creates duplicate work.
- **Persistently unscoreable job on expeditions:** Because manual and scheduled expeditions call `enqueue_jobs(..., include_failed=False)`, a job whose queue row has already exhausted its 3 attempts and reached `failed` will not loop infinitely on every subsequent expedition. Users can still retry explicitly via **Retry Failed** (`POST /api/v1/scoring/queue/retry-failed`) or **Score All Pending** (`POST /api/v1/scoring/score-all`), both of which reset `attempts = 0`.
- **Job previously marked `completed` in queue re-enters `pending_flare`:** If a row in `scoring_queue_items` was `completed` while `user_job_states.triage_status` is back in `pending_flare`, `enqueue_jobs()` resets it to `queued` with `attempts = 0` so it is scored cleanly.
- **Solo-chunk malformed LLM output loop:** Bounded strictly by `next_attempts < 3` (maximum 3 attempts total) with exponential backoff on single-item chunks.
- **Multi-user isolation:** Every `user_job_states` read/write and `scoring_queue_items` enqueue/claim/retry query filters strictly by `user_id`. User A's expedition never enqueues or mutates User B's queue rows.
- **Missing Dossier or `manual_batch` provider:** Both manual and scheduled call sites guard on `get_dossier(...) is not None` and `configured_fallback_targets(...)`, leaving `queued_for_scoring == 0`.

## Risks / Trade-offs

- **Slightly higher immediate queue volume on manual expeditions touching existing unqueued `pending_flare` jobs:** → *Mitigation:* Only unqueued, non-failed `pending_flare` jobs are enqueued; active `queued`/`in_flight` items are untouched, and `ScoringWorker` already paces requests by `scoring_rpm` and supports Pause/Resume and fallback chains.
- **Scheduled runs now enqueue jobs previously deferred past `max_batch`:** → *Mitigation:* This is the exact intended fix for multi-run ingestion pipelines; pre-existing untouched `pending_flare` jobs that did not transition during the scheduled run remain unqueued.
- **Single-item validation backoff uses `next_attempt_at`:** → *Mitigation:* In-process `_loop()` wakes up every `5.0s` when idle or immediately when woken, so a `1s`–`2s` backoff completes within seconds without blocking other queued chunks if `claim_next_chunk` skips items with future `next_attempt_at`.

## Verification Plan

- **Backend (`make check`):** Extend `backend/tests/test_scoring_queue.py` and `backend/tests/test_scheduler.py` using mocked HTTP transports and recorded/inline JSON fixtures (zero live network calls):
  - Manual expedition auto-enqueues a deferred/retried-detail job and an existing unqueued `pending_flare` job, skips an existing `failed` queue row (`include_failed=False`), and preserves `queued_for_scoring == 0` without a Dossier or under `manual_batch`.
  - Scheduled expedition auto-enqueues a previously seen job that transitions from `filtered_location` / `filtered_keywords` to `pending_flare` on Run 2 while still leaving untouched pre-existing `pending_flare` backlogs unqueued.
  - Solo-chunk `ScorerValidationError` retries with `next_attempt_at` backoff on attempts 1 and 2, succeeds on attempt 3, and transitions to `failed` when failing all 3 attempts.
  - `enqueue_jobs()` (`score-all`) resets `attempts = 0` on re-queued `failed` and `completed` items.
- **Web (`make web-check`):** Extend `web/src/features/expeditions/ExpeditionsPage.test.tsx` to assert `GET /api/v1/scoring/queue` is immediately refetched after `POST /api/v1/expeditions` succeeds.
- Confirm all modified test files are already executed automatically by `Makefile` (`make check`, `make web-check`) and `.github/workflows/ci.yml`.
