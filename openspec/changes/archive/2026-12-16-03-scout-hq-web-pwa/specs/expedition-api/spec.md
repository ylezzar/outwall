# Spec Delta

## ADDED Requirements

### Requirement: Configurable CORS for Local and Self-Hosted Web Clients
The FastAPI service SHALL expose a configurable `OUTWALL_CORS_ORIGINS` setting (defaulting to local Vite development and preview origins `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:4173`, and `http://127.0.0.1:4173`) and mount CORS middleware permitting `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, and `OPTIONS` requests from configured origins without wildcarding credentials.

#### Scenario: Browser preflight and API requests from configured origin succeed
- **WHEN** a Web client at `http://localhost:5173` sends an `OPTIONS` preflight or `GET /api/v1/jobs` request with `Origin: http://localhost:5173`
- **THEN** the API MUST respond with matching `Access-Control-Allow-Origin: http://localhost:5173` and allow `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, and `OPTIONS` methods

#### Scenario: Unconfigured external origin does not receive CORS allow header
- **WHEN** a request carries an `Origin` not listed in `OUTWALL_CORS_ORIGINS`
- **THEN** the API MUST NOT echo that origin in `Access-Control-Allow-Origin`

## MODIFIED Requirements

### Requirement: Job Query and Pending-Batch Export
The API SHALL expose `GET /api/v1/jobs` (supporting filters for `triage_status`, `flare`, `landing_odds`, `salary_status`, `company_id`, `territory_id`, `min_pre_score`, `search`, and pagination), `GET /api/v1/jobs/{id}`, and `GET /api/v1/jobs/pending-batch`. Job responses SHALL include Stage-3 scoring and triage metadata (`landing_odds`, `notes`, `scoring_provider`, `scoring_model`, `scored_at`, `status_updated_at` as defined on summary and detail schemas).

#### Scenario: Pending-batch endpoint returns full JD context for Stage-3 scoring
- **WHEN** a client calls `GET /api/v1/jobs/pending-batch?limit=25`
- **THEN** the response MUST return up to 25 jobs in `pending_flare` state ordered by `pre_score` descending, each including `description_text`, `matched_territory`, `min_base_floor`, and `salary_status`

#### Scenario: Filtering jobs by flare and landing odds returns matching scored jobs
- **WHEN** a client calls `GET /api/v1/jobs?flare=green&landing_odds=High`
- **THEN** the response MUST return only jobs for the active user whose `flare == "green"` and `landing_odds == "High"`, including `landing_odds`, `scoring_provider`, `scoring_model`, and `scored_at`

#### Scenario: Filtering jobs by salary_status returns exact salary-floor matches and rejects invalid values
- **WHEN** a client calls `GET /api/v1/jobs?salary_status=meets_floor` or `GET /api/v1/jobs?salary_status=unlisted`
- **THEN** the response MUST return only jobs for the active user with that `salary_status` and an accurate `total` pagination count, and calling `GET /api/v1/jobs?salary_status=invalid` MUST return `422 Unprocessable Entity`
