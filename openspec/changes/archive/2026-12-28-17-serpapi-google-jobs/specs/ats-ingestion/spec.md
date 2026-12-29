# Spec Delta

## Purpose

Extend Outwall's ATS connector registry, relative posted-date parser, and expedition ingestion loop to support a compliant, quota-safe, secret-redacting `serpapi_google_jobs` connector backed by SerpApi's official Google Jobs JSON API with offline fixture test coverage.

## MODIFIED Requirements

### Requirement: Pluggable Public ATS Connector Registry
The system SHALL support a registry of public ATS connectors covering `apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`, `oracle_recruiting`, `eightfold`, `rippling`, `comeet`, `ukg_pro`, `google_careers`, and `serpapi_google_jobs`, each implementing `check`, `list_jobs`, and `fetch_detail`.

#### Scenario: Unknown connector type is rejected
- **WHEN** a user registers or invokes a company configured with an unsupported `connector_type`
- **THEN** the service MUST return a clear validation error (`422` on API creation, structured error on expedition run) without crashing other companies

### Requirement: Offline Fixture Test Coverage
All ATS connectors MUST have automated unit tests driven by recorded/mocked JSON, HTML, or XML payloads with zero live network access in CI.

#### Scenario: Connector parser tests execute offline
- **WHEN** the test suite runs with outbound network disabled
- **THEN** all 14 connector parsers, including `serpapi_google_jobs` and Eightfold `apply_v2` legacy mode, and `fetch_detail` extractors MUST pass against local fixtures

### Requirement: Normalized Posted Timestamp at Ingestion
All ATS connectors SHALL emit a normalized UTC `posted_at` timestamp parsed from their raw date field, and expedition ingestion SHALL persist it to `jobs.posted_at` while keeping the raw `posted_date` string unchanged. Missing or unparseable dates SHALL yield `posted_at = null` without failing ingestion.

#### Scenario: Absolute ATS date formats parse to UTC timestamps
- **WHEN** connectors parse fixtures with Apple `postingDate: "2026-12-10"`, Amazon `posted_date: "December 11, 2026"`, Ashby `publishedAt: "2026-12-09T10:00:00Z"`, SmartRecruiters `releasedDate: "2026-12-08T15:30:00.000Z"`, Greenhouse `updated_at: "2026-12-10T18:00:00Z"`, or Lever `createdAt: 1796900000000`
- **THEN** each `NormalizedJob.posted_at` MUST be the matching UTC datetime (`2026-12-10T00:00:00Z`, `2026-12-11T00:00:00Z`, `2026-12-09T10:00:00Z`, `2026-12-08T15:30:00Z`, `2026-12-10T18:00:00Z`, and the epoch-millisecond equivalent), and `posted_date` MUST stay the raw source string

#### Scenario: Workday relative dates resolve against the fetch time
- **WHEN** Workday returns `postedOn: "Posted Today"`, `"Posted 2 Days Ago"`, `"Posted 30+ Days Ago"`, or an unrecognized phrase, and the fetch date is `2026-12-21`
- **THEN** `posted_at` MUST resolve to `2026-12-21T00:00:00Z`, `2026-12-19T00:00:00Z`, `2026-11-21T00:00:00Z`, or `null` respectively, while `postedOn` is used from the detail payload when the list row has no date

#### Scenario: Google Jobs relative dates without a Posted prefix resolve against fetch time
- **WHEN** `parse_posted_at` parses `"Today"`, `"Yesterday"`, `"45 minutes ago"`, `"12 hours ago"`, `"3 days ago"`, `"1 day ago"`, `"2 weeks ago"`, `"1 month ago"`, or `"30+ days ago"` with reference UTC timestamp `2026-12-27T18:00:00Z`
- **THEN** it MUST return the corresponding aware UTC `datetime` resolved relative to `now` (day-level phrases resolving to UTC `00:00:00Z` of that calendar date, hour/minute phrases subtracting the elapsed interval, weeks subtracting `7 * N` days, months subtracting `30 * N` days) without raising, while preserving raw `posted_date` unchanged

#### Scenario: Missing or unparseable raw dates do not fail ingestion
- **WHEN** an ATS row has no date field or a raw date string that matches no supported format
- **THEN** the connector MUST emit `posted_at = None`, keep the raw `posted_date` as-is (or `None`), and the expedition MUST continue processing remaining jobs

#### Scenario: Re-ingestion refreshes posted_at without erasing known dates
- **WHEN** an expedition re-ingests an existing job whose incoming `posted_at` is a timestamp, versus an existing job whose incoming `posted_at` is `None`
- **THEN** the stored `jobs.posted_at` MUST update to the incoming timestamp in the first case, and MUST keep the stored value in the second case

#### Scenario: Migration backfills posted_at for existing jobs
- **WHEN** the data backfill runs on existing `jobs` rows that hold absolute date formats such as `"2026-12-10"`, `"December 11, 2026"`, ISO timestamps, or epoch milliseconds, as well as stored Workday relative strings or blank values
- **THEN** rows with parseable absolute values MUST receive the normalized UTC `posted_at`, stored Workday relative strings MUST resolve against the job's `last_seen_at` UTC date, rows with unknown or blank values MUST stay `posted_at = null`, and raw `posted_date` values MUST remain unchanged

## ADDED Requirements

### Requirement: SerpApi Google Jobs Ingestion and Normalization
The `serpapi_google_jobs` connector SHALL query SerpApi's official Google Jobs JSON endpoint (`GET https://serpapi.com/search.json?engine=google_jobs`) using polite non-retried HTTP requests (`retry_429=False`), default `max_pages` to `1`, support optional `location`, `gl`, `hl`, `chips`, and word-boundary `company_match` filtering, and emit normalized jobs with full descriptions (`detail_fetched == True`).

#### Scenario: Single-page normalization maps jobs_results and preserves unlisted salaries
- **WHEN** a `serpapi_google_jobs` company with configured `query` and valid `OUTWALL_SERPAPI_API_KEY` calls `list_jobs` against a mocked `jobs_results[]` payload containing entries with and without `detected_extensions.salary`
- **THEN** each emitted `NormalizedJob` MUST map `job_id` to `external_id`, `title` to `title`, `location` to `locations`/`location_raw`, `description` to `description_text` with `detail_fetched == True`, `detected_extensions.posted_at` to `posted_date` and parsed UTC `posted_at`, `detected_extensions.salary` to `salary_raw` (keeping unlisted salaries as `None`), `detected_extensions.work_from_home: true` to `workplace_type == "remote"` (and `None` when absent/false), and the first valid HTTP `apply_options[].link` (falling back to `share_link`) to `url`; calling `fetch_detail` MUST be a no-op issuing `0` HTTP requests

#### Scenario: Pagination follows next_page_token up to max_pages and deduplicates
- **WHEN** `max_pages` is configured to `2` and page 1 returns `serpapi_pagination.next_page_token` alongside `jobs_results[]`
- **THEN** the connector MUST issue a second request passing `next_page_token`, deduplicate overlapping `job_id` entries across pages, stop once `max_pages` pages are fetched, and stop early if `next_page_token` is omitted or repeated

#### Scenario: Word-boundary company_match filters out unrelated employers and partial matches
- **WHEN** `company_match` is set to `"AMD, Advanced Micro Devices"` (or `"Meta"`) and `jobs_results[]` contains `"AMD"`, `"Advanced Micro Devices"`, `"Lambda"`, `"Amdocs"`, and `"Metal Works"`
- **THEN** only entries whose `company_name` matches a configured alias on word boundaries (case-insensitive) MUST be emitted, rejecting partial-word false positives such as `"Lambda"`, `"Amdocs"`, and `"Metal Works"`

#### Scenario: Empty Google Jobs response succeeds while SerpApi API errors fail cleanly
- **WHEN** SerpApi returns a JSON payload containing `"error": "Google hasn't returned any results for this query."` versus an account/query error such as `"Invalid API key"` or `"Your account has run out of searches"`
- **THEN** the empty-result payload MUST yield `[]` from `list_jobs` and `HealthCheckResult(ok=True, sample_count=0)` from `check`, whereas other `"error"` payloads MUST raise a redacted `ConnectorError` (and return `ok=False` from `check`)

### Requirement: SerpApi Secret Hygiene and Defensive Redaction
The `serpapi_google_jobs` connector MUST read its API key exclusively from `OUTWALL_SERPAPI_API_KEY` in the runtime environment, MUST refuse keys supplied inside `connector_config_json`, and MUST defensively redact the raw secret across all error paths.

#### Scenario: Missing API key fails fast with zero outbound requests and isolates other companies
- **WHEN** `OUTWALL_SERPAPI_API_KEY` is unset or blank and `check`, `list_jobs`, or an expedition runs for a `serpapi_google_jobs` company alongside healthy companies
- **THEN** the connector MUST issue `0` outbound HTTP requests, `check` MUST return `ok: false` with an actionable error mentioning `OUTWALL_SERPAPI_API_KEY`, `list_jobs` MUST raise `ConnectorError`, and the expedition MUST record the error under `stats_json.errors[company_id]` while continuing all remaining companies

#### Scenario: api_key in connector_config_json is rejected
- **WHEN** a `serpapi_google_jobs` connector is instantiated or invoked with an `"api_key"` entry inside `connector_config_json`
- **THEN** the connector MUST reject it with a `ConnectorError` directing the user to set `OUTWALL_SERPAPI_API_KEY` in `.env` and MUST never use the config value in outbound requests

#### Scenario: API key is redacted from HTTP, network, and JSON error messages
- **WHEN** an outbound SerpApi request fails with an HTTP 4xx/5xx error, a network/timeout exception echoing the request URL, or a JSON `"error"` message containing the API key or `api_key=...` query substring
- **THEN** every surfaced `ConnectorError` message, `HealthCheckResult.error`, and persisted `companies.last_error` MUST replace the raw API key and any `api_key=...` value with `[redacted]`

### Requirement: Per-Company Expedition Refresh Cooldown
Expedition ingestion SHALL honor an optional `min_refresh_hours` value in a company's `connector_config_json` to skip re-fetching recently succeeded companies and conserve metered API quota.

#### Scenario: Recently succeeded company within min_refresh_hours is skipped cleanly
- **WHEN** a company configured with `min_refresh_hours: 24` completed a successful (non-error, non-skipped) expedition fetch within the last 24 hours and another expedition runs
- **THEN** the expedition MUST skip calling `connector.list_jobs()` for that company (`0` outbound HTTP requests), record the company ID under `stats_json["skipped_cooldown"]`, and leave `companies.last_error` and `stats_json["errors"]` free of cooldown errors

#### Scenario: Expired cooldown, prior error, and health checks do not block fetching
- **WHEN** `min_refresh_hours` has elapsed since the last successful expedition fetch, OR the previous expedition recorded an error for that company, OR `POST /api/v1/companies/check` / `POST /api/v1/companies/test` ran in between
- **THEN** the next expedition MUST execute `connector.list_jobs()` normally, and health checks MUST neither enforce nor consume the expedition refresh cooldown
