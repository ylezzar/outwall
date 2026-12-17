# Spec Delta

## MODIFIED Requirements

### Requirement: Health Check and Seeded Local Default Context
The API SHALL expose `GET /health` and automatically seed a default local user (`local-default`) with default territories, curated companies, and default schedule settings on first startup when empty, returning database connectivity plus additive worker and scheduler status summaries.

#### Scenario: Fresh database initializes cleanly on startup
- **WHEN** the FastAPI service starts against an empty database
- **THEN** `GET /health` MUST return `200 OK` with database connectivity status, worker/scheduler status summaries, and default user `local-default` plus seed territories MUST exist

### Requirement: Expedition Execution and Funnel Telemetry
The API SHALL expose `POST /api/v1/expeditions` to run ingestion + Stage-2 filtering for all enabled companies or specified `company_ids` (supporting optional `auto_score: bool = True`), returning funnel counts plus `trigger_source` and `queued_for_scoring` while persisting an expedition record retrievable via `GET /api/v1/expeditions/{id}`.

#### Scenario: Triggering an expedition filters postings and exports pending_flare jobs
- **WHEN** a client calls `POST /api/v1/expeditions` with `company_ids: ["apple"]` and `max_batch: 25`
- **THEN** the service MUST fetch postings, apply territory/title/keyword/salary filters, persist `user_job_states`, auto-enqueue newly unseen `ready_for_flare` jobs when an automated scorer and Dossier exist (leaving `queued_for_scoring == 0` under `manual_batch` or missing Dossier), and return an expedition object with `trigger_source`, `queued_for_scoring`, `raw_fetched`, `new_unseen`, `territory_matched`, `passed_pre_filter`, `salary_rejected`, and `ready_for_flare` counts

## ADDED Requirements

### Requirement: Scoring Queue Control and Backlog Drain Endpoints
The API SHALL expose `POST /api/v1/scoring/score-all` (`202 Accepted`), `GET /api/v1/scoring/queue`, `POST /api/v1/scoring/queue/pause`, `POST /api/v1/scoring/queue/resume`, and `POST /api/v1/scoring/queue/retry-failed` to drain the `pending_flare` backlog and control the background scoring worker.

#### Scenario: Score-all returns 202 Accepted and enqueues pending backlog
- **WHEN** an automated scorer and Dossier are configured and a client calls `POST /api/v1/scoring/score-all`
- **THEN** the endpoint MUST enqueue all `pending_flare` jobs for the active user, wake the background worker, and immediately return `202 Accepted` with queued and worker status metadata

#### Scenario: Score-all rejects missing Dossier or manual_batch configuration
- **WHEN** a client calls `POST /api/v1/scoring/score-all` without a configured Dossier or while `scorer_provider` is `"manual_batch"` with no automated fallback chain
- **THEN** the API MUST return `400 Bad Request` with an explicit error detail

#### Scenario: Queue pause, resume, and retry-failed update worker state cleanly
- **WHEN** a client calls `POST /api/v1/scoring/queue/pause`, `POST /api/v1/scoring/queue/resume`, or `POST /api/v1/scoring/queue/retry-failed`
- **THEN** `GET /api/v1/scoring/queue` MUST reflect `paused == true`, `paused == false`, or re-queued failed items alongside `queued_count`, `in_flight_count`, `failed_count`, `active_provider`, `active_model`, `cooldown_until`, and `fallback_chain`

### Requirement: Schedule Configuration and Test Notification Endpoints
The API SHALL expose `GET /api/v1/schedule`, `PUT /api/v1/schedule`, and `POST /api/v1/notifications/test` for configuring recurring expeditions, checking non-secret notification channel availability, and verifying delivery on demand.

#### Scenario: Updating schedule validates cron and IANA timezone and returns next_run_at
- **WHEN** a client sends `PUT /api/v1/schedule` with a valid 5-field cron expression and IANA timezone
- **THEN** the API MUST return `200 OK` with persisted schedule settings, computed `next_run_at`, and non-secret `notification_channels` status flags, while invalid cron or timezone values MUST return `422 Unprocessable Entity`

#### Scenario: Test notification endpoint returns per-channel status
- **WHEN** a client calls `POST /api/v1/notifications/test`
- **THEN** the API MUST return `200 OK` with per-channel delivery status (`channel`, `ok`, `detail`, `error`) without exposing any credentials or modifying job `notified_at` timestamps
