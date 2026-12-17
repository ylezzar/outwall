# expedition-api Specification

## Purpose

Expose a versioned, OpenAPI 3.1 REST API for managing tracked companies, regional salary territories, expedition runs, and filtered job batches across Web, CLI, and Apple native clients.

## Requirements

### Requirement: Health Check and Seeded Local Default Context
The API SHALL expose `GET /health` and automatically seed a default local user (`local-default`) with default territories, curated companies, and default schedule settings on first startup when empty, returning database connectivity plus additive worker and scheduler status summaries.

#### Scenario: Fresh database initializes cleanly on startup
- **WHEN** the FastAPI service starts against an empty database
- **THEN** `GET /health` MUST return `200 OK` with database connectivity status, worker/scheduler status summaries, and default user `local-default` plus seed territories MUST exist

### Requirement: Company and Territory Management Endpoints
The API SHALL expose endpoints to list, create, toggle, and live-check companies (`GET/POST /api/v1/companies`, `PATCH /api/v1/companies/{id}`, `POST /api/v1/companies/check`) and manage user territories (`GET/PUT /api/v1/territories`).

#### Scenario: Live source health check reports per-company status
- **WHEN** a client calls `POST /api/v1/companies/check`
- **THEN** the response MUST return per-company `ok`, `sample_count`, `note`, and `error` fields for each enabled company

### Requirement: Expedition Execution and Funnel Telemetry
The API SHALL expose `POST /api/v1/expeditions` to run ingestion + Stage-2 filtering for all enabled companies or specified `company_ids` (supporting optional `auto_score: bool = True`), returning funnel counts plus `trigger_source` and `queued_for_scoring` while persisting an expedition record retrievable via `GET /api/v1/expeditions/{id}`.

#### Scenario: Triggering an expedition filters postings and exports pending_flare jobs
- **WHEN** a client calls `POST /api/v1/expeditions` with `company_ids: ["apple"]` and `max_batch: 25`
- **THEN** the service MUST fetch postings, apply territory/title/keyword/salary filters, persist `user_job_states`, auto-enqueue newly unseen `ready_for_flare` jobs when an automated scorer and Dossier exist (leaving `queued_for_scoring == 0` under `manual_batch` or missing Dossier), and return an expedition object with `trigger_source`, `queued_for_scoring`, `raw_fetched`, `new_unseen`, `territory_matched`, `passed_pre_filter`, `salary_rejected`, and `ready_for_flare` counts

### Requirement: Job Query and Pending-Batch Export
The API SHALL expose `GET /api/v1/jobs` (with `triage_status`, `flare`, `landing_odds`, `salary_status`, `company_id`, `territory_id`, `min_pre_score`, `search`, and pagination), `GET /api/v1/jobs/{id}`, and `GET /api/v1/jobs/pending-batch`. Job payloads SHALL include Stage-3 scoring, triage, and resume-tailoring metadata (`tailored_resume_count`, `applied_tailor_session_id`).

#### Scenario: Pending-batch endpoint returns full JD context for Stage-3 scoring
- **WHEN** a client calls `GET /api/v1/jobs/pending-batch?limit=25`
- **THEN** the response MUST return up to 25 jobs in `pending_flare` state ordered by `pre_score` descending, each including `description_text`, `matched_territory`, `min_base_floor`, and `salary_status`

#### Scenario: Filtering jobs by flare and landing odds returns matching scored jobs
- **WHEN** a client calls `GET /api/v1/jobs?flare=green&landing_odds=High`
- **THEN** the response MUST return only jobs for the active user whose `flare == "green"` and `landing_odds == "High"`, including `landing_odds`, `scoring_provider`, `scoring_model`, and `scored_at`

#### Scenario: Filtering jobs by salary_status returns exact salary-floor matches and rejects invalid values
- **WHEN** a client calls `GET /api/v1/jobs?salary_status=meets_floor` or `GET /api/v1/jobs?salary_status=unlisted`
- **THEN** the response MUST return only jobs for the active user with that `salary_status` and an accurate `total` pagination count, and calling `GET /api/v1/jobs?salary_status=invalid` MUST return `422 Unprocessable Entity`

#### Scenario: Job summary and detail responses expose user-scoped tailored_resume_count and applied_tailor_session_id
- **WHEN** user A completes 2 tailor sessions for a job and links session 2 as `applied_tailor_session_id`, while user B has 0 tailor sessions for the same shared job
- **THEN** `GET /api/v1/jobs` and `GET /api/v1/jobs/{id}` for user A MUST report `tailored_resume_count == 2` and `applied_tailor_session_id == <session_2_id>`, while user B sees `tailored_resume_count == 0` and `applied_tailor_session_id == null`

### Requirement: Expedition Chunked Flare Scoring Endpoint
The API SHALL expose `POST /api/v1/expeditions/{id}/score` to score expedition `{id}`'s `pending_flare` jobs in chunks via `gemini`, `openai`, `anthropic`, `ollama`, or `manual_batch`, returning `404` for missing expeditions and `400` if no Dossier exists for automated providers. Automated runs SHALL persist verdicts and update `expeditions.stats_json.scoring`; `manual_batch` SHALL return pending job IDs with zero LLM calls.

#### Scenario: Triggering expedition scoring runs chunked LLM evaluation and updates telemetry
- **WHEN** a client calls `POST /api/v1/expeditions/{id}/score` with `provider: "gemini"` and `chunk_size: 2` for an expedition that produced 3 `pending_flare` jobs and a configured user Dossier
- **THEN** the service MUST invoke the mocked Gemini scorer across 2 chunks, apply deterministic hard rules, transition the jobs to `triage_status = "scored"` with `scoring_provider`, `scoring_model`, and `scored_at` populated, persist summary counts in `expeditions.stats_json.scoring`, and return `200 OK`

#### Scenario: Manual batch mode prepares pending IDs without calling an LLM
- **WHEN** a client calls `POST /api/v1/expeditions/{id}/score` with `provider: "manual_batch"`
- **THEN** the endpoint MUST return `200 OK` with `status: "awaiting_manual_scores"` and the list of `pending_flare` job IDs while making zero external requests and leaving jobs in `pending_flare`

#### Scenario: Missing expedition or missing dossier returns explicit client error
- **WHEN** a client calls `POST /api/v1/expeditions/nonexistent/score` or calls `POST /api/v1/expeditions/{id}/score` with an automated provider before creating a Dossier
- **THEN** the API MUST return `404 Not Found` for the missing expedition and `400 Bad Request` for the missing Dossier

### Requirement: Manual and Agent Batch Score Ingestion
The API SHALL expose `POST /api/v1/jobs/scores` accepting strict Flare score entries, applying deterministic hard-rule Red Flare enforcement, persisting Stage-3 evaluation fields and scoring metadata, transitioning `pending_flare` jobs to `scored` while preserving `saved`, `applied`, or `dismissed` statuses, and reporting ingested counts, overrides, and `not_found_job_ids`.

#### Scenario: Manual batch ingestion applies hard rules and preserves manual triage statuses
- **WHEN** a client submits two scores via `POST /api/v1/jobs/scores`—one for a `pending_flare` job requiring ITAR US Person authorization (submitted as `green` / `85`) and one for a job already marked `saved`—plus one unknown `job_id`
- **THEN** the API MUST return `200 OK` with `ingested: 2`, `hard_rule_overrides: 1`, and the unknown ID in `not_found_job_ids`, downgrade the ITAR job to `flare = "red"` / `landing_odds = "Skip"` / `triage_status = "scored"`, and keep the second job's `triage_status` as `"saved"`

#### Scenario: Invalid batch score payload fails validation
- **WHEN** a client submits a score entry with `score: 150` or an invalid `flare` value to `POST /api/v1/jobs/scores`
- **THEN** the API MUST return `422 Unprocessable Entity` without modifying database state

### Requirement: User Job Triage Status and Notes Updates
The API SHALL expose `PATCH /api/v1/jobs/{id}/status` to update a user's `triage_status` to `"saved"`, `"applied"`, or `"dismissed"`, update `notes`, and/or link `applied_tailor_session_id` (requiring at least one of `triage_status`, `notes`, or `applied_tailor_session_id` in the request), recording `status_updated_at` and returning the updated full job detail. Subsequent expeditions and batch score ingestions MUST preserve `saved`, `applied`, and `dismissed` statuses.

#### Scenario: Updating job status and notes persists and survives re-ingestion
- **WHEN** a client sends `PATCH /api/v1/jobs/{id}/status` with `triage_status: "saved"` and `notes: "Strong platform match"`
- **THEN** the API MUST return `200 OK` with `triage_status == "saved"`, `notes == "Strong platform match"`, and a non-null `status_updated_at`, and re-running an expedition MUST preserve `triage_status == "saved"`

#### Scenario: Linking a tailored resume session while marking applied validates ownership and job match
- **WHEN** a client sends `PATCH /api/v1/jobs/{id}/status` with `triage_status: "applied"` and `applied_tailor_session_id` belonging to the active user and that `job_id`
- **THEN** the API MUST return `200 OK` with `triage_status == "applied"` and `applied_tailor_session_id` persisted; if `applied_tailor_session_id` does not exist for that user or belongs to a different job, the API MUST return `404 Not Found` or `422 Unprocessable Entity` respectively

#### Scenario: Invalid status transition or unknown job returns 422 or 404
- **WHEN** a client sends `triage_status: "pending_flare"` or omits all of `triage_status`, `notes`, and `applied_tailor_session_id` to `PATCH /api/v1/jobs/{id}/status`
- **THEN** the API MUST return `422 Unprocessable Entity`, and requesting an unknown `job_id` MUST return `404 Not Found`

### Requirement: Configurable CORS for Local and Self-Hosted Web Clients
The FastAPI service SHALL expose a configurable `OUTWALL_CORS_ORIGINS` setting (defaulting to local Vite development and preview origins `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:4173`, and `http://127.0.0.1:4173`) and mount CORS middleware permitting `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, and `OPTIONS` requests from configured origins without wildcarding credentials.

#### Scenario: Browser preflight and API requests from configured origin succeed
- **WHEN** a Web client at `http://localhost:5173` sends an `OPTIONS` preflight or `GET /api/v1/jobs` request with `Origin: http://localhost:5173`
- **THEN** the API MUST respond with matching `Access-Control-Allow-Origin: http://localhost:5173` and allow `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, and `OPTIONS` methods

#### Scenario: Unconfigured external origin does not receive CORS allow header
- **WHEN** a request carries an `Origin` not listed in `OUTWALL_CORS_ORIGINS`
- **THEN** the API MUST NOT echo that origin in `Access-Control-Allow-Origin`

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
