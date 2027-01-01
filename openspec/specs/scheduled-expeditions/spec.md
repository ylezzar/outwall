# scheduled-expeditions Specification

## Purpose

Enable per-user recurring ATS expeditions configured via a 5-field cron expression and IANA timezone, running ingestion and Stage-2 filtering on newly unseen jobs only, auto-enqueuing newly surfaced candidates for background scoring, and enforcing strict overlap protection.

## Requirements

### Requirement: Cron and IANA Timezone Schedule Configuration
The system SHALL persist a per-user `user_schedules` configuration containing `enabled`, a 5-field `cron_expression`, an IANA `timezone`, optional `company_ids`, `max_batch`, `auto_score`, `notify_enabled`, `notify_min_flare`, and DST-aware `next_run_at` computed in UTC.

#### Scenario: Valid cron expression and IANA timezone compute exact next UTC run
- **WHEN** a schedule is saved with `enabled: true`, `cron_expression: "0 8 * * *"`, and `timezone: "America/Toronto"`
- **THEN** the service MUST validate both fields, persist the schedule, and compute `next_run_at` in UTC matching 08:00 local Toronto time (accounting for EST/EDT DST transitions)

#### Scenario: Invalid cron expression or unknown IANA timezone fails validation
- **WHEN** a client submits `cron_expression: "not-a-cron"` or `timezone: "Mars/Olympus"`
- **THEN** validation MUST fail with `422 Unprocessable Entity` without modifying the stored schedule

### Requirement: Newly-Unseen-Only Scheduled Execution
When an enabled schedule reaches `next_run_at <= now`, the scheduler SHALL run ingestion and Stage-2 filtering (`trigger_source = "scheduled"`), preserve all `scored`, `saved`, `applied`, and `dismissed` jobs, and auto-enqueue every job that newly transitions into `pending_flare` during that run without sweeping untouched pre-existing `pending_flare` backlogs or re-queuing `failed` queue rows.

#### Scenario: Due scheduled tick discovers and enqueues only newly unseen jobs
- **WHEN** a user has 5 pre-existing `pending_flare` backlog jobs and a due scheduled expedition discovers 2 newly unseen `ready_for_flare` jobs plus 3 previously scored jobs
- **THEN** the scheduler MUST create an expedition with `trigger_source == "scheduled"`, preserve the 3 already-scored jobs, enqueue ONLY the 2 newly ready jobs into `scoring_queue_items`, leave the 5 pre-existing `pending_flare` backlog jobs unqueued, and advance `next_run_at`

#### Scenario: Previously deferred or filtered job resolving to pending_flare on scheduled Run 2 is auto-enqueued
- **WHEN** a job's catalog row was created during an earlier run and landed in `filtered_location`, `filtered_keywords`, or `filtered_salary` (for example, because `max_batch` deferred its detail fetch or `fetch_detail` failed transiently), and a subsequent due scheduled expedition fetches its details and transitions it to `pending_flare`
- **THEN** the scheduler MUST auto-enqueue that newly ready job into `scoring_queue_items`, increment `queued_for_scoring` accordingly, and still skip any job whose queue row is already `queued`, `in_flight`, or `failed`

### Requirement: Strict Overlap Protection and Stale Lock Recovery
Before executing a scheduled expedition, the scheduler SHALL acquire an overlap lock on `user_schedules`; if a prior scheduled run is still active, it SHALL skip launching a duplicate expedition, record `last_status = "skipped_overlap"`, and recover expired stale locks on startup.

#### Scenario: Concurrent scheduler tick skips when prior run lock is active
- **WHEN** a user's `user_schedules` row holds an active `running_lock_owner` within the lock TTL when `next_run_at <= now`
- **THEN** the scheduler MUST NOT launch a second expedition, MUST record `last_status = "skipped_overlap"`, and MUST advance `next_run_at` to the next cron occurrence

#### Scenario: Expired stale schedule lock recovers cleanly on startup
- **WHEN** the service restarts with a `running_lock_owner` whose `running_lock_acquired_at` is older than the stale lock TTL
- **THEN** startup recovery MUST clear the stale lock and mark any orphaned `"running"` scheduled expedition as `"failed"` so subsequent ticks execute normally
