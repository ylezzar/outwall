# Spec Delta

## MODIFIED Requirements

### Requirement: Company and Territory Management Endpoints
The API SHALL expose endpoints to list, create, update, toggle, delete (cascading ingested jobs), and live-check companies (`GET/POST /api/v1/companies`, `PATCH/DELETE /api/v1/companies/{id}`, `POST /api/v1/companies/check`, `POST /api/v1/companies/test`, `POST /api/v1/companies/parse-url`) and manage user territories (`GET/PUT /api/v1/territories`).

#### Scenario: Live source health check reports per-company status
- **WHEN** a client calls `POST /api/v1/companies/check`
- **THEN** the response MUST return per-company `ok`, `sample_count`, `note`, and `error` fields for each enabled company

#### Scenario: Deleting a company removes the portal and cascades its ingested jobs
- **WHEN** a client calls `DELETE /api/v1/companies/{id}` for an existing company with ingested jobs
- **THEN** the API MUST return `204 No Content`, remove the company row and all cascaded `jobs` (and linked user job states), and subsequent `DELETE` or `PATCH` calls on `{id}` MUST return `404 Not Found`

## ADDED Requirements

### Requirement: Stateless Pre-Save Company Connection Testing
The API SHALL expose `POST /api/v1/companies/test` accepting `{connector_type, connector_config_json}`, running the matching connector's `check(bypass_circuit=True)` without reading or writing database records, and returning `{ok, sample_count, note, error}`.

#### Scenario: Valid connector config returns live sample count without database writes
- **WHEN** a client submits a supported `connector_type` and valid `connector_config_json` to `POST /api/v1/companies/test`
- **THEN** the API MUST execute `connector.check(bypass_circuit=True)` against the mocked/public ATS endpoint, return `200 OK` with `ok: true`, `sample_count`, `note`, and `error: null`, and leave the `companies` table unmodified

#### Scenario: Reachability failure or missing config key returns ok false with descriptive error
- **WHEN** the target ATS endpoint returns an HTTP error (`404`/`429`) or a required config field (such as `board_token` or `tenant`) is missing
- **THEN** `POST /api/v1/companies/test` MUST return `200 OK` with `ok: false`, `sample_count: 0`, and a non-empty `error` message without modifying database state

#### Scenario: Unsupported connector type fails schema validation
- **WHEN** a client submits an unknown `connector_type` to `POST /api/v1/companies/test`
- **THEN** the API MUST return `422 Unprocessable Entity` listing the supported connector types

### Requirement: Deterministic Career URL Auto-Fill Parser
The API SHALL expose `POST /api/v1/companies/parse-url` accepting `{url}` and deterministically parsing supported public ATS career URLs offline (zero outbound HTTP requests) into `{id, name, connector_type, connector_config_json, broad_portal}` or returning `422 Unprocessable Entity` for unsupported URLs.

#### Scenario: Greenhouse, Lever, Ashby, and SmartRecruiters URLs parse deterministically
- **WHEN** a client submits a Greenhouse (`boards.greenhouse.io/<token>` or `job-boards.greenhouse.io/<token>`), Lever (`jobs.lever.co/<site>`), Ashby (`jobs.ashbyhq.com/<job_board_name>`), or SmartRecruiters (`jobs.smartrecruiters.com/<company_identifier>` or `careers.smartrecruiters.com/<company_identifier>`) URL to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with a valid slug `id` (`^[a-z0-9][a-z0-9_-]*$`), derived `name`, `broad_portal: false`, matching `connector_type`, and exact extracted `connector_config_json` (`board_token`, `site`, `job_board_name`, or `company_identifier`)

#### Scenario: Workday URLs parse tenant, wd_instance, and site with or without locale prefix
- **WHEN** a client submits `https://<tenant>.<wd_instance>.myworkdayjobs.com/(?:[a-z]{2}(?:-[a-zA-Z]{2})?/)?<site>` (including optional `/job/...` subpaths) to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "workday"`, `broad_portal: false`, and `connector_config_json` containing `tenant`, `wd_instance`, `site`, `search_text`, `limit`, and `max_pages` without mistaking a lowercase site name for a locale

#### Scenario: Apple and Amazon career URLs parse as broad portals
- **WHEN** a client submits a `jobs.apple.com` or `amazon.jobs` / `www.amazon.jobs` URL to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "apple"` or `"amazon"`, `broad_portal: true`, and populated connector defaults (including extracted locale/query parameters when present)

#### Scenario: Unsupported or malformed career URL returns 422 with clear guidance
- **WHEN** a client submits a blank string, non-HTTP(S) scheme, unknown career host (e.g., `https://example.com/careers`), or incomplete ATS URL missing its board/site identifier
- **THEN** `POST /api/v1/companies/parse-url` MUST return `422 Unprocessable Entity` with a clear `detail` message naming the supported ATS URL formats

### Requirement: OpenAPI Contract and Multi-Client Generated Type Synchronization
Updating `expedition-api` schemas or routes SHALL keep `docs/openapi.json` and the generated TypeScript (`web/src/api/generated.ts`) and Swift (`apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/`) client contracts synchronized with zero drift.

#### Scenario: Contract drift checks pass across backend, web, and Apple targets
- **WHEN** OpenAPI schema export and client type generators run in CI or locally
- **THEN** `docs/openapi.json`, `web/src/api/generated.ts`, and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/` MUST match the committed files byte-for-byte
