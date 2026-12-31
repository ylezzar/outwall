# Spec Delta

## MODIFIED Requirements

### Requirement: Newly-Unseen-Only Scheduled Execution
When an enabled schedule reaches `next_run_at <= now`, the scheduler SHALL run ingestion and Stage-2 filtering (`trigger_source = "scheduled"`), preserve all `scored`, `saved`, `applied`, and `dismissed` jobs, and auto-enqueue every job that newly transitions into `pending_flare` during that run without sweeping untouched pre-existing `pending_flare` backlogs or re-queuing `failed` queue rows.

#### Scenario: Due scheduled tick discovers and enqueues only newly unseen jobs
- **WHEN** a user has 5 pre-existing `pending_flare` backlog jobs and a due scheduled expedition discovers 2 newly unseen `ready_for_flare` jobs plus 3 previously scored jobs
- **THEN** the scheduler MUST create an expedition with `trigger_source == "scheduled"`, preserve the 3 already-scored jobs, enqueue ONLY the 2 newly ready jobs into `scoring_queue_items`, leave the 5 pre-existing `pending_flare` backlog jobs unqueued, and advance `next_run_at`

#### Scenario: Previously deferred or filtered job resolving to pending_flare on scheduled Run 2 is auto-enqueued
- **WHEN** a job's catalog row was created during an earlier run and landed in `filtered_location`, `filtered_keywords`, or `filtered_salary` (for example, because `max_batch` deferred its detail fetch or `fetch_detail` failed transiently), and a subsequent due scheduled expedition fetches its details and transitions it to `pending_flare`
- **THEN** the scheduler MUST auto-enqueue that newly ready job into `scoring_queue_items`, increment `queued_for_scoring` accordingly, and still skip any job whose queue row is already `queued`, `in_flight`, or `failed`
