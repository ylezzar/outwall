# expedition-api Specification

## Purpose

Expose a versioned, OpenAPI 3.1 REST API for managing tracked companies, regional salary territories, expedition runs, and filtered job batches across Web, CLI, and Apple native clients.

## Requirements

### Requirement: Health Check and Seeded Local Default Context
The API SHALL expose `GET /health` and automatically seed a default local user (`local-default`) with default territories and curated companies on first startup when empty.

#### Scenario: Fresh database initializes cleanly on startup
- **WHEN** the FastAPI service starts against an empty database
- **THEN** `GET /health` MUST return `200 OK` with database connectivity status, and default user `local-default` plus seed territories MUST exist

### Requirement: Company and Territory Management Endpoints
The API SHALL expose endpoints to list, create, toggle, and live-check companies (`GET/POST /api/v1/companies`, `PATCH /api/v1/companies/{id}`, `POST /api/v1/companies/check`) and manage user territories (`GET/PUT /api/v1/territories`).

#### Scenario: Live source health check reports per-company status
- **WHEN** a client calls `POST /api/v1/companies/check`
- **THEN** the response MUST return per-company `ok`, `sample_count`, `note`, and `error` fields for each enabled company

### Requirement: Expedition Execution and Funnel Telemetry
The API SHALL expose `POST /api/v1/expeditions` to run ingestion + Stage-2 filtering for all enabled companies or specified `company_ids`, returning funnel counts and persisting an expedition record retrievable via `GET /api/v1/expeditions/{id}`.

#### Scenario: Triggering an expedition filters postings and exports pending_flare jobs
- **WHEN** a client calls `POST /api/v1/expeditions` with `company_ids: ["apple"]` and `max_batch: 25`
- **THEN** the service MUST fetch postings, apply territory/title/keyword/salary filters, persist `user_job_states`, and return an expedition object with `raw_fetched`, `new_unseen`, `territory_matched`, `passed_pre_filter`, `salary_rejected`, and `ready_for_flare` counts

### Requirement: Job Query and Pending-Batch Export
The API SHALL expose `GET /api/v1/jobs` (supporting filters for `triage_status`, `flare`, `company_id`, `territory_id`, `min_pre_score`, `search`, and pagination), `GET /api/v1/jobs/{id}`, and `GET /api/v1/jobs/pending-batch`.

#### Scenario: Pending-batch endpoint returns full JD context for Stage-3 scoring
- **WHEN** a client calls `GET /api/v1/jobs/pending-batch?limit=25`
- **THEN** the response MUST return up to 25 jobs in `pending_flare` state ordered by `pre_score` descending, each including `description_text`, `matched_territory`, `min_base_floor`, and `salary_status`
