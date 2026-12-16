# Spec Delta

## ADDED Requirements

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
The API SHALL expose `PATCH /api/v1/jobs/{id}/status` to update a user's `triage_status` to `"saved"`, `"applied"`, or `"dismissed"` and/or update `notes` (requiring at least one of `triage_status` or `notes` in the request), recording `status_updated_at` and returning the updated full job detail. Subsequent expeditions and batch score ingestions MUST preserve `saved`, `applied`, and `dismissed` statuses.

#### Scenario: Updating job status and notes persists and survives re-ingestion
- **WHEN** a client sends `PATCH /api/v1/jobs/{id}/status` with `triage_status: "saved"` and `notes: "Strong platform match"`
- **THEN** the API MUST return `200 OK` with `triage_status == "saved"`, `notes == "Strong platform match"`, and a non-null `status_updated_at`, and re-running an expedition MUST preserve `triage_status == "saved"`

#### Scenario: Invalid status transition or unknown job returns 422 or 404
- **WHEN** a client sends `triage_status: "pending_flare"` or omits both `triage_status` and `notes` to `PATCH /api/v1/jobs/{id}/status`
- **THEN** the API MUST return `422 Unprocessable Entity`, and requesting an unknown `job_id` MUST return `404 Not Found`

## MODIFIED Requirements

### Requirement: Job Query and Pending-Batch Export
The API SHALL expose `GET /api/v1/jobs` (supporting filters for `triage_status`, `flare`, `landing_odds`, `company_id`, `territory_id`, `min_pre_score`, `search`, and pagination), `GET /api/v1/jobs/{id}`, and `GET /api/v1/jobs/pending-batch`. Job responses SHALL include Stage-3 scoring and triage metadata (`landing_odds`, `notes`, `scoring_provider`, `scoring_model`, `scored_at`, `status_updated_at` as defined on summary and detail schemas).

#### Scenario: Pending-batch endpoint returns full JD context for Stage-3 scoring
- **WHEN** a client calls `GET /api/v1/jobs/pending-batch?limit=25`
- **THEN** the response MUST return up to 25 jobs in `pending_flare` state ordered by `pre_score` descending, each including `description_text`, `matched_territory`, `min_base_floor`, and `salary_status`

#### Scenario: Filtering jobs by flare and landing odds returns matching scored jobs
- **WHEN** a client calls `GET /api/v1/jobs?flare=green&landing_odds=High`
- **THEN** the response MUST return only jobs for the active user whose `flare == "green"` and `landing_odds == "High"`, including `landing_odds`, `scoring_provider`, `scoring_model`, and `scored_at`
