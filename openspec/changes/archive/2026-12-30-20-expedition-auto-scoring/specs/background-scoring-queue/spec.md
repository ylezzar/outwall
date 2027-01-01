# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: Single-Item Validation Failure Retry and Attempt Budget Reset
The background scoring worker SHALL retry unscored items from structured-output validation errors up to 3 total attempts even when a chunk contains a single item, using bounded exponential backoff for single-item retries, and SHALL reset `attempts` to `0` whenever a previously `failed` or `completed` queue item is explicitly re-enqueued.

#### Scenario: Single-item chunk validation error retries up to 3 attempts with backoff
- **WHEN** a chunk containing 1 job receives a `ScorerValidationError` on attempts 1 and 2 and succeeds on attempt 3
- **THEN** the worker MUST re-queue the item after attempt 1 and attempt 2 with a future `next_attempt_at` backoff (rather than marking it `failed` on attempt 1) and complete it on attempt 3; if validation still fails on attempt 3, the item MUST transition to `failed`

#### Scenario: Re-enqueuing a failed or completed item resets attempts to zero
- **WHEN** an existing `scoring_queue_items` row in `failed` or `completed` status with `attempts >= 1` is re-enqueued via `score-all` (or a `completed` row whose job re-entered `pending_flare` is re-enqueued by an expedition)
- **THEN** the queue MUST transition the row back to `queued` with `attempts == 0`, `next_attempt_at == null`, `locked_by == null`, `locked_at == null`, and `last_error == null`
