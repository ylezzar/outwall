# Spec Delta

## MODIFIED Requirements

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
