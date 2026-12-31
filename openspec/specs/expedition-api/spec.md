# expedition-api Specification

## Purpose

Expose a versioned, OpenAPI 3.1 REST API for managing tracked companies, regional salary territories, expedition runs, and filtered job batches across Web, CLI, and Apple native clients.

## Requirements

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

### Requirement: Expedition Execution and Funnel Telemetry
The API SHALL expose `POST /api/v1/expeditions` to run ingestion and Stage-2 filtering (supporting `auto_score: bool = True`), returning funnel counts, `trigger_source`, and `queued_for_scoring` while persisting a record retrievable via `GET /api/v1/expeditions/{id}`. When `auto_score` is `true` with an automated scorer and Dossier, it SHALL enqueue all unqueued `ready_for_flare` jobs touched by the run (not only `new_unseen`), skipping `failed` queue items.

#### Scenario: Triggering an expedition filters postings and exports pending_flare jobs
- **WHEN** a client calls `POST /api/v1/expeditions` with `company_ids: ["apple"]` and `max_batch: 25`
- **THEN** the service MUST fetch postings, apply territory/title/keyword/salary filters, persist `user_job_states`, auto-enqueue every unqueued `ready_for_flare` job produced by the run (including previously seen jobs that just resolved or were previously unqueued in `pending_flare`) when an automated scorer and Dossier exist while leaving `failed` queue items untouched and `queued_for_scoring == 0` under `manual_batch` or missing Dossier, and return an expedition object with `trigger_source`, `queued_for_scoring`, `raw_fetched`, `new_unseen`, `territory_matched`, `passed_pre_filter`, `salary_rejected`, and `ready_for_flare` counts

### Requirement: Job Query and Pending-Batch Export
The API SHALL expose `GET /api/v1/jobs` (with `triage_status`, `flare`, `landing_odds`, `salary_status`, `workplace_type`, `company_id`, `territory_id`, `min_pre_score`, `search`, `sort`, and pagination), `GET /api/v1/jobs/{id}`, and `GET /api/v1/jobs/pending-batch`. Job payloads SHALL include `workplace_type`, `posted_at`, Stage-3 scoring, triage, and resume-tailoring metadata (`tailored_resume_count`, `applied_tailor_session_id`).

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

#### Scenario: Posted-date sort places newest dated jobs first and undated jobs at the top
- **WHEN** a client calls `GET /api/v1/jobs?sort=posted_desc&limit=2&offset=0` and page 2 with `offset=2`
- **THEN** the response MUST order all jobs by `posted_at` descending with `posted_at == null` jobs placed before every dated job, break ties by `first_seen_at` descending then `id` ascending, keep an accurate `total`, and return stable non-overlapping pages

#### Scenario: Default and invalid sort parameters behave deterministically
- **WHEN** a client omits `sort`, passes `sort=score`, or passes `sort=invalid` to `GET /api/v1/jobs`
- **THEN** omitted and `score` MUST keep `pre_score` descending then `last_seen_at` descending, and `sort=invalid` MUST return `422 Unprocessable Entity`

#### Scenario: Job payloads expose normalized posted_at alongside raw posted_date
- **WHEN** `GET /api/v1/jobs` or `GET /api/v1/jobs/{id}` returns jobs with a parsed date and jobs without one
- **THEN** each payload MUST include `posted_at` as an ISO-8601 UTC timestamp or `null`, and MUST keep the raw `posted_date` string unchanged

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
- **WHEN** a client submits `https://<tenant>.<wd_instance>.myworkdayjobs.com/(?:[a-z]{2}(?:-[a-zA-Z]{2})?/)?<site>` or `https://<wd_instance>.myworkdaysite.com/(?:[a-z]{2}(?:-[a-zA-Z]{2})?/)?recruiting/<tenant>/<site>` (including optional `/job/...` subpaths) to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "workday"`, `broad_portal: false`, and `connector_config_json` containing `tenant`, `wd_instance`, `site`, `search_text`, `limit`, and `max_pages` without mistaking a lowercase site name for a locale; hyphenated host labels on `myworkdayjobs.com` MUST map to underscore tenant IDs (`vhr-genband` → `vhr_genband`), and `myworkdaysite.com` drafts MUST include `host: "<wd_instance>.myworkdaysite.com"`

#### Scenario: Oracle Recruiting Cloud URLs parse host and site number
- **WHEN** a client submits an Oracle Recruiting Cloud URL such as `https://fa-extu-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/requisitions` to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "oracle_recruiting"`, `broad_portal: false`, and `connector_config_json` containing `host`, `site_number` (e.g., `CX_1`), `search_text`, `limit`, and `max_pages`

#### Scenario: Rippling URLs parse board slug deterministically
- **WHEN** a client submits `https://ats.rippling.com/<slug>` (with optional `/jobs` or `/jobs/<id>` subpath) to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "rippling"`, `broad_portal: false`, valid derived `id` and `name`, and `connector_config_json: { "slug": "<slug>" }`

#### Scenario: UKG Pro Recruiting URLs parse host, tenant, and board ID
- **WHEN** a client submits `https://<host>/<tenant>/JobBoard/<board_id>` where `<host>` matches `*.ultipro.com` or `*.ultipro.ca` (with optional query parameters or subpaths) to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "ukg_pro"`, `broad_portal: false`, and `connector_config_json` containing `host`, `tenant`, `board_id`, `search_text`, `limit`, and `max_pages`

#### Scenario: Google Careers URLs parse as a broad google_careers portal
- **WHEN** a client submits a `careers.google.com` or `www.google.com/about/careers/...` (or `google.com/about/careers/...`) URL to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `id: "google"`, `name: "Google"`, `connector_type: "google_careers"`, `broad_portal: true`, and default `connector_config_json` (`query`, `employer`, `max_jobs`)

#### Scenario: Apple and Amazon career URLs parse as broad portals
- **WHEN** a client submits a `jobs.apple.com` or `amazon.jobs` / `www.amazon.jobs` URL to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "apple"` or `"amazon"`, `broad_portal: true`, and populated connector defaults (including extracted locale/query parameters when present)

#### Scenario: Unsupported or malformed career URL returns 422 with clear guidance
- **WHEN** a client submits a blank string, non-HTTP(S) scheme, unknown career host (e.g., `https://example.com/careers`), or incomplete ATS URL missing its board/site identifier (including an Oracle `*.oraclecloud.com` URL without `/sites/<site_number>`, `ats.rippling.com` without `<slug>`, or `recruiting2.ultipro.com` without `/<tenant>/JobBoard/<board_id>`)
- **THEN** `POST /api/v1/companies/parse-url` MUST return `422 Unprocessable Entity` with a clear `detail` message naming the supported ATS URL formats

### Requirement: Additive Default Company Seeding
Startup seeding SHALL add default catalog companies whose IDs are missing from `companies` without modifying, re-enabling, or deleting existing company rows, and the default catalog SHALL include verified direct-portal entries plus entries for compliant API-backed connectors requiring a user-supplied `.env` key.

#### Scenario: Existing catalog gains missing defaults without overwriting edits
- **WHEN** `seed_defaults` runs against a database whose `companies` table contains edited defaults, a removed default company, and a custom company
- **THEN** the missing default company MUST be inserted with its defaults, while edited default rows and custom rows MUST keep their existing name, connector config, enabled state, and other fields

#### Scenario: Verified config-only companies are seeded on supported connectors
- **WHEN** `seed_defaults` runs against an empty companies table with the default seed file
- **THEN** the catalog MUST include verified entries for Ericsson on `eightfold` (with `host` and `domain`), Oracle on `oracle_recruiting` (with `host` and `site_number`), Ford on `oracle_recruiting` (with the verified Oracle host behind `apply.ford.com` and `site_number: "CX_1"`), Ribbon Communications on `workday` (`tenant: "vhr_genband"`, `wd_instance: "wd1"`, `site: "ribboncareers"`), and A10 Networks on `workday` (`tenant: "osv_a10networks"`, `wd_instance: "wd503"`, `site: "A10CareerSite"`), and each entry MUST use only existing connector types with `enabled: true` and complete config values

#### Scenario: Verified extended connector companies are seeded with live-checked configs
- **WHEN** `seed_defaults` runs against an empty companies table with the default seed file
- **THEN** the catalog MUST also include enabled entries for Uber (`id: "uber"`, `oracle_recruiting`, `host: "iaziqy.fa.ocs.oraclecloud.com"`, `site_number: "CX_1"`, `broad_portal: true`), NetApp (`id: "netapp"`, `eightfold`, `host: "netapp.eightfold.ai"`, `domain: "netapp.com"`, `api_mode: "apply_v2"`, `broad_portal: true`), Todyl (`id: "todyl"`, `rippling`, `slug: "todyl-inc"`, `broad_portal: false`), DriveNets (`id: "drivenets"`, `comeet`, `company_uid: "72.006"`, non-empty public `token`, `broad_portal: false`), AppLogic Networks (`id: "applogicnetworks"`, `ukg_pro`, `host: "recruiting2.ultipro.com"`, `tenant: "PRO1053PROC"`, `board_id: "d6eed263-4950-420d-b9f8-5b1a441c931e"`, `broad_portal: false`), and Google (`id: "google"`, `google_careers`, `max_jobs: 500`, `broad_portal: true`), and MUST omit `palantir` from defaults

#### Scenario: SerpApi Google Jobs companies are seeded enabled by default
- **WHEN** `seed_defaults` runs against an empty companies table with the default seed file
- **THEN** the catalog MUST include `amd`, `meta`, `github`, `keysight`, `molex`, and `siemens` on `serpapi_google_jobs`, each with `enabled: true`, `broad_portal: true`, `max_pages: 1`, `min_refresh_hours: 24`, non-empty `query` and `company_match`, `location: "United States"`, `gl: "us"`, `hl: "en"`, `chips: "date_posted:week"`, and NO `api_key` field in `connector_config_json`, totaling `62` enabled default companies

#### Scenario: Only portal-verified entries enter the default catalog
- **WHEN** a candidate company's direct public ATS portal is blocked, challenged, disallowed by `robots.txt`, or unverified
- **THEN** the catalog MUST NOT add guessed or scraping-based direct-portal entries for it; such employers MAY be seeded only through a compliant official API connector (such as `serpapi_google_jobs`) with `enabled: true`, explicit quota-safe defaults, and fail-fast missing-key diagnostics

#### Scenario: Existing installs receive new default companies without overwriting local edits
- **WHEN** `seed_defaults` runs against an existing database that lacks Ericsson, Oracle, Ford, Ribbon Communications, A10 Networks, Uber, NetApp, Todyl, DriveNets, AppLogic Networks, Google, AMD, Meta, GitHub, Keysight, Molex, or Siemens while holding edited existing company rows
- **THEN** the missing new defaults MUST be inserted and all existing company rows MUST keep their stored name, connector config, enabled state, and other fields

### Requirement: API Rejection of Secret Keys in SerpApi Connector Config
The company management API SHALL reject any `api_key` key inside `connector_config_json` for `serpapi_google_jobs` companies with HTTP `422 Unprocessable Entity` so secrets are never persisted in SQLite or passed in company payloads.

#### Scenario: Create, update, and test endpoints reject api_key in serpapi_google_jobs config
- **WHEN** a client sends `connector_config_json` containing `"api_key"` to `POST /api/v1/companies`, `POST /api/v1/companies/test`, or `PATCH /api/v1/companies/{id}` (whether `connector_type: "serpapi_google_jobs"` is supplied in the payload or inherited from the existing company record)
- **THEN** the API MUST return `422 Unprocessable Entity` with a `detail` message instructing the user to set `OUTWALL_SERPAPI_API_KEY` in `.env`, without writing to the database or making outbound HTTP requests

### Requirement: OpenAPI Contract and Multi-Client Generated Type Synchronization
Updating `expedition-api` schemas or routes SHALL keep `docs/openapi.json` and the generated TypeScript (`web/src/api/generated.ts`) and Swift (`apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/`) client contracts synchronized with zero drift.

#### Scenario: Contract drift checks pass across backend, web, and Apple targets
- **WHEN** OpenAPI schema export and client type generators run in CI or locally
- **THEN** `docs/openapi.json`, `web/src/api/generated.ts`, and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/` MUST match the committed files byte-for-byte

### Requirement: Bulk Dismiss Scored Jobs by Filter Scope
The API SHALL expose `POST /api/v1/jobs/dismiss-bulk` accepting the filter parameters of `GET /api/v1/jobs` (no pagination). For the active user only, it SHALL set `triage_status` to `"dismissed"` and record `status_updated_at` on every matching job currently in `scored` state, leaving saved and applied jobs untouched, and return the count of dismissed jobs.

#### Scenario: Dismissing a tab scope updates every matching scored job across all pages
- **WHEN** the active user has 318 `scored` Amber Flare jobs across multiple pages and calls `POST /api/v1/jobs/dismiss-bulk?flare=amber&triage_status=scored`
- **THEN** the response MUST be `200 OK` with `{"dismissed": 318}`, every matching `scored` row MUST now have `triage_status == "dismissed"` with non-null `status_updated_at`, and `GET /api/v1/jobs?flare=amber&triage_status=scored` MUST return `total == 0`

#### Scenario: Active filters narrow the bulk dismiss scope and other users stay untouched
- **WHEN** a client calls `POST /api/v1/jobs/dismiss-bulk?flare=green&triage_status=scored&company_id=apple` while another company has matching green scored jobs and another user has states for the same jobs
- **THEN** only the active user's `scored` green Apple jobs MUST be dismissed, while other companies' jobs and all other users' states MUST remain unchanged

#### Scenario: Saved and applied jobs are never bulk dismissed
- **WHEN** a bulk dismiss request matches jobs whose `triage_status` is `saved` or `applied`
- **THEN** those rows MUST keep their status, and `dismissed` MUST count only rows that were `scored`

#### Scenario: Repeating the same bulk dismiss is idempotent
- **WHEN** the same `POST /api/v1/jobs/dismiss-bulk` request is sent again after all matching scored jobs are dismissed
- **THEN** the response MUST be `200 OK` with `{"dismissed": 0}` and no row state changes

#### Scenario: Unscoped or invalid bulk dismiss requests are rejected
- **WHEN** a client calls `POST /api/v1/jobs/dismiss-bulk` with no filter parameters, or with an invalid `salary_status` or `workplace_type` value
- **THEN** the unscoped request MUST return `400 Bad Request` with zero rows changed, and invalid enum filters MUST return `422 Unprocessable Entity`

### Requirement: Company LeetCode Interview Flag and Pre-Tagged Defaults
The shared `companies` catalog SHALL store a non-null boolean `requires_leetcode` flag (defaulting to `false`), expose it on company management API payloads (`GET /api/v1/companies`, `POST /api/v1/companies`, and `PATCH /api/v1/companies/{id}`), and pre-tag researched Tier 1 and Tier 2 LeetCode-gating employers without overwriting existing user edits.

#### Scenario: Creating and updating companies persists requires_leetcode
- **WHEN** a client sends `POST /api/v1/companies` omitting `requires_leetcode` and another request with `requires_leetcode: true`, then sends `PATCH /api/v1/companies/{id}` with `requires_leetcode: false`
- **THEN** the first company MUST persist and return `requires_leetcode: false`, the second MUST persist and return `requires_leetcode: true`, and the `PATCH` update MUST return `200 OK` with `requires_leetcode: false` persisted on subsequent `GET /api/v1/companies` calls

#### Scenario: Migration adds requires_leetcode and performs one-time backfill safely
- **WHEN** Alembic upgrades an existing database lacking `companies.requires_leetcode` to head
- **THEN** the migration MUST add non-null `requires_leetcode` with server default `false`, set `requires_leetcode = true` for any present company IDs in the 22 researched Tier 1 + Tier 2 set (`amazon`, `apple`, `databricks`, `google`, `meta`, `microsoft`, `oracle`, `snap`, `uber`, `arista`, `broadcom`, `cisco`, `crowdstrike`, `datadog`, `fortinet`, `netskope`, `nvidia`, `paloaltonetworks`, `purestorage`, `qualcomm`, `samsung`, `zscaler`), and safely skip IDs absent from the table without failing

#### Scenario: Re-running seeding or migrations never overwrites manual toggles
- **WHEN** a user has toggled a pre-tagged company's `requires_leetcode` to `false` (or an untagged company to `true`) and `seed_defaults` runs again or migration checks run against an already-migrated schema
- **THEN** the existing company row's `requires_leetcode` value MUST remain unchanged

#### Scenario: Seed defaults pre-tag Tier 1 and Tier 2 companies on fresh startup
- **WHEN** `seed_defaults` runs against an empty `companies` table using `backend/seed/defaults.json`
- **THEN** every seeded company belonging to the Tier 1 + Tier 2 list present in the seed file MUST be created with `requires_leetcode == true`, and all other seeded companies MUST be created with `requires_leetcode == false`

### Requirement: Job-Level LeetCode Exposure and Query Filtering
Job read and status-update responses (`GET /api/v1/jobs`, `GET /api/v1/jobs/{id}`, and `PATCH /api/v1/jobs/{id}/status`) SHALL expose `requires_leetcode` derived from the job's parent company, and both `GET /api/v1/jobs` and `POST /api/v1/jobs/dismiss-bulk` SHALL accept an optional `requires_leetcode` boolean query filter.

#### Scenario: Job summary and detail payloads reflect parent company requires_leetcode
- **WHEN** a company's `requires_leetcode` flag is `true` and later toggled to `false` via `PATCH /api/v1/companies/{id}`
- **THEN** `GET /api/v1/jobs`, `GET /api/v1/jobs/{id}`, and `PATCH /api/v1/jobs/{id}/status` MUST immediately return `requires_leetcode: true` before the toggle and `requires_leetcode: false` after the toggle without requiring re-ingestion or backfilling the `jobs` table

#### Scenario: Filtering jobs by requires_leetcode returns exact matches and rejects invalid booleans
- **WHEN** a client calls `GET /api/v1/jobs?requires_leetcode=false` or `GET /api/v1/jobs?requires_leetcode=true`
- **THEN** the response MUST return only jobs whose parent company matches that boolean flag with an accurate `total` count, and calling `GET /api/v1/jobs?requires_leetcode=maybe` MUST return `422 Unprocessable Entity`

#### Scenario: Bulk dismiss honors requires_leetcode as a valid filter scope
- **WHEN** the active user has scored Amber jobs from both LeetCode and non-LeetCode companies and calls `POST /api/v1/jobs/dismiss-bulk?requires_leetcode=false` (with or without `flare`/`triage_status` filters)
- **THEN** the endpoint MUST treat `requires_leetcode` as a valid filter (MUST NOT reject as unscoped `400`), dismiss only the active user's `scored` jobs whose parent company has `requires_leetcode == false`, leave LeetCode company jobs untouched, and return `422 Unprocessable Entity` for invalid boolean values

### Requirement: LeetCode Flag Scoring Isolation
The `requires_leetcode` company attribute SHALL remain strictly informational and filterable and SHALL NOT alter Stage-2 deterministic filtering, `GET /api/v1/jobs/pending-batch` payloads, Stage-3 AI scoring prompts or scores, or hard-rule Flare verdicts.

#### Scenario: Toggling requires_leetcode leaves scoring pipeline outputs unchanged
- **WHEN** a job belongs to a company with `requires_leetcode == true` versus `false`
- **THEN** `GET /api/v1/jobs/pending-batch` MUST keep its existing schema without requiring `requires_leetcode`, and Stage-2 pre-filter results, Stage-3 AI scores, and hard-rule Dealbreaker checks MUST behave identically regardless of `requires_leetcode`
