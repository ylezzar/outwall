# Spec Delta

## Purpose

Extend seeded default territories, territory CRUD payloads, and job query/filter APIs to expose `remote_only` and normalized `workplace_type` across all OpenAPI clients.

## MODIFIED Requirements

### Requirement: Health Check and Seeded Local Default Context
The API SHALL expose `GET /health` and automatically seed a default local user (`local-default`) with default territories (including `remote_canada` and `remote_us` alongside the 6 regional territories), curated companies, and default schedule settings on first startup when empty, returning database connectivity plus additive worker and scheduler status summaries.

#### Scenario: Fresh database initializes cleanly on startup
- **WHEN** the FastAPI service starts against an empty database
- **THEN** `GET /health` MUST return `200 OK` with database connectivity status, worker/scheduler status summaries, and default user `local-default` seeded with all 6 regional territories plus `remote_canada` (`country: "CA"`, `currency: "CAD"`, `min_base_salary: 155000`, `priority: 7`, `remote_only: true`, `state_abbrev: null`) and `remote_us` (`country: "US"`, `currency: "USD"`, `min_base_salary: 165000`, `priority: 8`, `remote_only: true`, `state_abbrev: null`)

#### Scenario: Seeding never overwrites existing user territories
- **WHEN** `seed_defaults` runs against a database where the user already has one or more configured territories (including custom edits or removed defaults)
- **THEN** existing territories MUST remain completely untouched and neither `remote_canada` nor `remote_us` MUST be forcibly re-inserted

### Requirement: Company and Territory Management Endpoints
The API SHALL expose endpoints to list, create, update, toggle, delete (cascading ingested jobs), and live-check companies (`GET/POST /api/v1/companies`, `PATCH/DELETE /api/v1/companies/{id}`, `POST /api/v1/companies/check`, `POST /api/v1/companies/test`, `POST /api/v1/companies/parse-url`) and manage user territories (`GET/PUT /api/v1/territories`) including per-territory `remote_only`.

#### Scenario: Live source health check reports per-company status
- **WHEN** a client calls `POST /api/v1/companies/check`
- **THEN** the response MUST return per-company `ok`, `sample_count`, `note`, and `error` fields for each enabled company

#### Scenario: Deleting a company removes the portal and cascades its ingested jobs
- **WHEN** a client calls `DELETE /api/v1/companies/{id}` for an existing company with ingested jobs
- **THEN** the API MUST return `204 No Content`, remove the company row and all cascaded `jobs` (and linked user job states), and subsequent `DELETE` or `PATCH` calls on `{id}` MUST return `404 Not Found`

#### Scenario: Territory PUT and GET persist remote_only and default omitted values to false
- **WHEN** a client sends `PUT /api/v1/territories` with one territory setting `remote_only: true` and another omitting `remote_only`
- **THEN** the API MUST return `200 OK` with `remote_only: true` persisted on the first territory, `remote_only: false` on the second, and return the same values on subsequent `GET /api/v1/territories` calls

### Requirement: Job Query and Pending-Batch Export
The API SHALL expose `GET /api/v1/jobs` (with `triage_status`, `flare`, `landing_odds`, `salary_status`, `workplace_type`, `company_id`, `territory_id`, `min_pre_score`, `search`, and pagination), `GET /api/v1/jobs/{id}`, and `GET /api/v1/jobs/pending-batch`. Job payloads SHALL include `workplace_type`, Stage-3 scoring, triage, and resume-tailoring metadata (`tailored_resume_count`, `applied_tailor_session_id`).

#### Scenario: Pending-batch endpoint returns full JD context for Stage-3 scoring
- **WHEN** a client calls `GET /api/v1/jobs/pending-batch?limit=25`
- **THEN** the response MUST return up to 25 jobs in `pending_flare` state ordered by `pre_score` descending, each including `description_text`, `workplace_type`, `matched_territory`, `min_base_floor`, and `salary_status`

#### Scenario: Filtering jobs by flare and landing odds returns matching scored jobs
- **WHEN** a client calls `GET /api/v1/jobs?flare=green&landing_odds=High`
- **THEN** the response MUST return only jobs for the active user whose `flare == "green"` and `landing_odds == "High"`, including `landing_odds`, `scoring_provider`, `scoring_model`, and `scored_at`

#### Scenario: Filtering jobs by salary_status returns exact salary-floor matches and rejects invalid values
- **WHEN** a client calls `GET /api/v1/jobs?salary_status=meets_floor` or `GET /api/v1/jobs?salary_status=unlisted`
- **THEN** the response MUST return only jobs for the active user with that `salary_status` and an accurate `total` pagination count, and calling `GET /api/v1/jobs?salary_status=invalid` MUST return `422 Unprocessable Entity`

#### Scenario: Filtering jobs by workplace_type returns exact matches and rejects invalid values
- **WHEN** a client calls `GET /api/v1/jobs?workplace_type=remote` or `workplace_type=hybrid`
- **THEN** the response MUST return only jobs for the active user with that `workplace_type` and an accurate `total` pagination count, and calling `GET /api/v1/jobs?workplace_type=invalid` MUST return `422 Unprocessable Entity`

#### Scenario: Job summary and detail responses expose user-scoped tailored_resume_count and applied_tailor_session_id
- **WHEN** user A completes 2 tailor sessions for a job and links session 2 as `applied_tailor_session_id`, while user B has 0 tailor sessions for the same shared job
- **THEN** `GET /api/v1/jobs` and `GET /api/v1/jobs/{id}` for user A MUST report `tailored_resume_count == 2` and `applied_tailor_session_id == <session_2_id>`, while user B sees `tailored_resume_count == 0` and `applied_tailor_session_id == null`
