# ats-ingestion Specification

## Purpose

Provide reliable, idempotent ingestion and health-checking of job postings from supported public ATS portals without brittle browser scraping or bot-gate bypassing.

## Requirements

### Requirement: Pluggable Public ATS Connector Registry
The system SHALL support a registry of public ATS connectors covering `apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`, `oracle_recruiting`, `eightfold`, `rippling`, `comeet`, `ukg_pro`, `google_careers`, and `serpapi_google_jobs`, each implementing `check`, `list_jobs`, and `fetch_detail`.

#### Scenario: Unknown connector type is rejected
- **WHEN** a user registers or invokes a company configured with an unsupported `connector_type`
- **THEN** the service MUST return a clear validation error (`422` on API creation, structured error on expedition run) without crashing other companies

### Requirement: Idempotent Job Deduplication and Location Merging
The system SHALL deduplicate ingested postings by `(company_id, external_id)` and merge multi-location entries reported as separate search rows for the same requisition.

#### Scenario: Apple search returns duplicate position IDs for different locations
- **WHEN** Apple's search endpoint returns multiple entries with the same `positionId` for different cities (e.g., San Diego and Sunnyvale)
- **THEN** the connector MUST emit a single normalized job record containing all unique location strings in `locations_json`

#### Scenario: Re-running ingestion updates existing job metadata without resetting user state
- **WHEN** an expedition fetches a job whose `(company_id, external_id)` already exists in `jobs`
- **THEN** `last_seen_at`, `title`, and `location_raw` MAY update, while existing `user_job_states.triage_status` values of `saved`, `applied`, or `dismissed` MUST be preserved

### Requirement: Per-Company Fault Isolation and Rate Limiting
An error on one company's ATS portal MUST NOT abort an expedition across remaining enabled companies, while rate-limited or challenged Workday portals MUST fail fast, respect per-host and shared-domain cooldowns, and isolate per-company failures without retry amplification.

#### Scenario: One portal returns HTTP 403 or times out during an expedition
- **WHEN** an expedition runs across multiple enabled companies and one non-challenged portal returns HTTP 403 or times out
- **THEN** the expedition MUST record the company-scoped error in `expeditions.stats_json.errors`, update `companies.last_error`, and continue processing all remaining companies

### Requirement: Offline Fixture Test Coverage
All ATS connectors MUST have automated unit tests driven by recorded/mocked JSON, HTML, or XML payloads with zero live network access in CI.

#### Scenario: Connector parser tests execute offline
- **WHEN** the test suite runs with outbound network disabled
- **THEN** all 14 connector parsers, including `serpapi_google_jobs` and Eightfold `apply_v2` legacy mode, and `fetch_detail` extractors MUST pass against local fixtures

### Requirement: Cloudflare Challenge Detection and Compliant Fail-Fast
When an ATS portal responds with a Cloudflare challenge (`cf-mitigated: challenge` header on HTTP 429 or HTTP 403), the HTTP client MUST immediately fail fast with a `PortalChallengeError` without retrying or attempting to bypass the challenge, and MUST record a host cooldown.

#### Scenario: Workday endpoint returns HTTP 429 with cf-mitigated challenge header
- **WHEN** a Workday portal returns HTTP 429 with `cf-mitigated: challenge` and no `Retry-After` header
- **THEN** the HTTP client MUST make exactly 1 attempt (zero retries), raise `PortalChallengeError`, and place that exact host into cooldown

#### Scenario: Portal returns HTTP 403 with cf-mitigated challenge header
- **WHEN** an ATS portal returns HTTP 403 with `cf-mitigated: challenge`
- **THEN** the HTTP client MUST make zero retries, raise `PortalChallengeError`, and never attempt CAPTCHA solving, proof-of-work solving, or anti-bot bypasses

### Requirement: Two-Tier In-Memory Workday Circuit Breaker and Cooldown
The HTTP client SHALL enforce an in-memory two-tier circuit breaker for `*.myworkdayjobs.com` portals: Tier 1 isolates individual throttled or challenged hosts into a per-host cooldown, and Tier 2 opens a shared `myworkdayjobs.com` domain circuit once the configured distinct-host failure threshold is reached within the cooldown window.

#### Scenario: Tier 1 per-host cooldown isolates one challenged Workday tenant from healthy tenants
- **WHEN** `bb.wd3.myworkdayjobs.com` fails with HTTP 429 or `cf-mitigated: challenge` during an expedition and `ciena.wd5.myworkdayjobs.com` runs next with `OUTWALL_WORKDAY_CIRCUIT_THRESHOLD=2`
- **THEN** `bb.wd3.myworkdayjobs.com` enters per-host cooldown immediately, while `ciena.wd5.myworkdayjobs.com` still executes and succeeds normally

#### Scenario: Tier 2 shared domain circuit short-circuits remaining Workday companies after threshold failures
- **WHEN** `2` distinct `*.myworkdayjobs.com` hosts fail with HTTP 429 or `cf-mitigated: challenge` within the cooldown window during an expedition or bulk health check
- **THEN** the shared `myworkdayjobs.com` circuit MUST open for `max(Retry-After, OUTWALL_WORKDAY_COOLDOWN_SECONDS)`, and all remaining Workday companies MUST fail fast with `CircuitOpenError` and `0` additional HTTP requests while non-Workday companies continue unaffected

#### Scenario: Cooldown expires cleanly after the configured window elapses
- **WHEN** the monotonic clock advances past the host cooldown and shared `myworkdayjobs.com` circuit expiry timestamp
- **THEN** subsequent Workday requests MUST resume normally without requiring a service restart

#### Scenario: Single-company health check probes past an active cooldown while bulk checks honor it
- **WHEN** `ciena.wd5.myworkdayjobs.com` is in cooldown and a client calls `POST /api/v1/companies/check` with `company_ids: ["ciena"]`
- **THEN** the endpoint MUST issue a single non-retried probe (`retry_429=False`) bypassing the circuit breaker, and if the probe returns HTTP 200 MUST clear that host's cooldown; whereas calling `POST /api/v1/companies/check` with omitted `company_ids` or multiple IDs MUST honor the active circuit breaker

### Requirement: Workday Stateless Request Hygiene and Serialized Detail Fetching
All Workday CXS requests MUST fail fast on HTTP 429 without retry amplification, omit persistent cross-request cookies, include standard Workday portal request headers (`Origin`, `Referer`, `Accept-Language`), and serialize per-company detail fetches while aborting remaining detail calls on rate-limit or challenge errors.

#### Scenario: HTTP client isolates cookies across requests
- **WHEN** a portal response sets `Set-Cookie` headers such as `__cf_bm`, `_cfuvid`, or `PLAY_SESSION`
- **THEN** subsequent requests issued by the HTTP client MUST NOT send those accumulated cookies back in a `Cookie` header

#### Scenario: Workday list and detail requests include standard headers and fail fast on HTTP 429
- **WHEN** `WorkdayConnector` executes `check`, `list_jobs`, or `fetch_detail`
- **THEN** every request MUST include `Origin`, `Referer`, and `Accept-Language` headers matching the tenant portal and MUST fail fast after `1` HTTP 429 response without retries

#### Scenario: Serialized Workday detail fetching aborts on first HTTP 429 or challenge
- **WHEN** a Workday company queues multiple jobs for `fetch_detail` and the first detail request returns HTTP 429 or `cf-mitigated: challenge`
- **THEN** detail requests MUST execute sequentially (`max_workers=1`) and remaining queued detail fetches for that company MUST abort immediately without issuing further HTTP requests

### Requirement: Persisted Job Detail Reuse and Placeholder Location Preservation
During expedition ingestion, existing job records MUST NOT have resolved location data overwritten by Workday placeholder location strings, and existing jobs that already have a stored description and non-placeholder locations MUST reuse persisted detail data without re-fetching `fetch_detail()`.

#### Scenario: Re-ingesting a Workday job with placeholder location preserves resolved locations and skips detail fetch
- **WHEN** an existing job in SQLite already has non-empty `description_text` and resolved `locations_json` (`["US, CA, Santa Clara", "US, WA, Redmond"]`) and a subsequent expedition receives a list row with `"3 Locations"`
- **THEN** the expedition MUST preserve the stored `locations_json` and `location_raw`, MUST mark the job as hydrated without calling `fetch_detail()`, and MUST issue `0` detail HTTP requests for that job

#### Scenario: New job or job with missing description or placeholder locations still fetches details
- **WHEN** an expedition encounters a newly unseen Workday job or an existing job whose `description_text` is empty or whose stored `locations_json` is still a placeholder
- **THEN** the expedition MUST queue the job for `fetch_detail()` within `max_batch` limits

### Requirement: Structured Workplace Type Normalization Across ATS Connectors
All supported public ATS connectors SHALL populate `NormalizedJob.workplace_type` with canonical values `"remote"`, `"hybrid"`, `"onsite"`, or `None` derived strictly from structured ATS fields, and expedition ingestion SHALL persist and reuse `jobs.workplace_type` without promoting mixed on-site and remote postings to `"remote"`.

#### Scenario: Ashby normalizes workplaceType and isRemote flags
- **WHEN** an Ashby posting specifies `workplaceType: "Remote"` or `isRemote: true` (without a contradicting `"Hybrid"`/`"OnSite"` value), or specifies `workplaceType: "Hybrid"` or `"OnSite"`
- **THEN** `AshbyConnector` MUST emit `workplace_type == "remote"`, `"hybrid"`, or `"onsite"` respectively, and `None` when neither field is present

#### Scenario: Lever normalizes workplaceType values
- **WHEN** a Lever posting includes `workplaceType` equal to `"remote"`, `"hybrid"`, or `"onsite"` (case-insensitive)
- **THEN** `LeverConnector` MUST emit the matching canonical `workplace_type`, and `None` for `"unspecified"` or missing values

#### Scenario: SmartRecruiters normalizes location remote and hybrid flags in list and detail
- **WHEN** a SmartRecruiters list or detail payload includes `location.remote: true` (and not `location.hybrid: true`) or `location.hybrid: true`
- **THEN** `SmartRecruitersConnector` MUST emit `workplace_type == "remote"` or `"hybrid"` respectively, and preserve or refine the value during `fetch_detail`

#### Scenario: Workday normalizes remoteType in list and detail and preserves cached values
- **WHEN** a Workday posting reports `remoteType` matching `"Remote"`, `"Hybrid"`, or `"On-Site"` / `"Onsite"` in list or detail responses, and a subsequent expedition reuses persisted job detail for a placeholder summary row
- **THEN** `WorkdayConnector` MUST emit the matching canonical `workplace_type`, and `run_expedition` MUST preserve the persisted `jobs.workplace_type` when the incoming summary omits it

#### Scenario: Apple normalizes homeOffice flag in list and detail
- **WHEN** an Apple Jobs search or detail response sets `homeOffice: true`
- **THEN** `AppleConnector` MUST emit `workplace_type == "remote"`, leaving `homeOffice: false` or omitted as `None` (unless a contradicting structured field is present)

#### Scenario: Amazon normalizes virtual-only postings without promoting mixed locations
- **WHEN** an Amazon Jobs posting has `location_type == "virtual"` or every location entry is explicitly virtual, versus a posting mixing an on-site city and a virtual location
- **THEN** `AmazonConnector` MUST emit `workplace_type == "remote"` for virtual-only postings and MUST NOT emit `workplace_type == "remote"` for mixed on-site + virtual postings

#### Scenario: Greenhouse leaves workplace_type unset without structured metadata
- **WHEN** a Greenhouse posting payload contains no structured remote/hybrid/onsite metadata field
- **THEN** `GreenhouseConnector` MUST emit `workplace_type == None` so downstream filtering relies solely on explicit location tokens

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

### Requirement: Oracle Recruiting Cloud Job Listing
The `oracle_recruiting` connector SHALL fetch public Oracle Recruiting Cloud requisitions for a configured `host` and `site_number` from the `recruitingCEJobRequisitions` resource using the `findReqs` finder with offset pagination and emit normalized jobs.

#### Scenario: Listing parses requisitions and paginates with offset
- **WHEN** an `oracle_recruiting` company with `host`, `site_number: "CX_1"`, `limit: 100`, and `max_pages: 2` calls `list_jobs` against a mocked two-page ORC response
- **THEN** the connector MUST request page one with `offset=0` and page two with `offset=100` inside the `findReqs` finder, deduplicate by requisition `Id`, and emit one `NormalizedJob` per requisition with `external_id` equal to `str(Id)`, `title` from `Title`, locations from `PrimaryLocation` plus secondary locations, `posted_date` from `PostedDate`, `posted_at` parsed from that date, and `workplace_type` normalized from `WorkplaceType`

### Requirement: Oracle Recruiting Cloud Detail Normalization
`fetch_detail` for `oracle_recruiting` SHALL fetch `recruitingCEJobRequisitionDetails` for the job `Id` and `site_number`, convert description HTML into plain text, and update locations, detail flag, and public posting URL.

#### Scenario: Detail merges description sections and secondary locations
- **WHEN** `fetch_detail` is called for an ORC job whose mocked detail payload contains description, qualifications, and responsibilities HTML plus additional locations
- **THEN** the returned job MUST have `detail_fetched == True`, sanitized plain-text `description_text` containing all non-empty sections, deduplicated `locations` including the primary and secondary locations, and a non-empty public URL whose path ends with the requisition `Id`

### Requirement: Oracle Recruiting Cloud Request Compliance and Errors
The `oracle_recruiting` connector SHALL use only public GET requests with per-host pacing and Retry-After handling, MUST fail fast on non-429 HTTP 4xx responses, and MUST NOT scrape HTML or bypass bot challenges.

#### Scenario: Rejected portal configuration returns an actionable error
- **WHEN** the public ORC endpoint answers with HTTP 400, 404, or 422 for a configured `host` or `site_number`
- **THEN** `check` MUST return `ok: false` with an error naming the Oracle Recruiting Cloud request failure, and `list_jobs` MUST raise `ConnectorError` after a single attempt without affecting other companies in an expedition

### Requirement: Eightfold PCSX Job Listing
The `eightfold` connector SHALL fetch jobs from the public PCSX search endpoint for a configured `host` and `domain`, advance by the fixed page size with `start`, and emit normalized jobs keyed by Eightfold position `id`.

#### Scenario: Search parses positions across fixed-size pages
- **WHEN** an `eightfold` company with `host`, `domain`, and `max_pages: 2` calls `list_jobs` against mocked PCSX search pages of 10 positions with `data.count` greater than 10
- **THEN** the connector MUST call `/api/pcsx/search` with `domain`, `query`, `location`, and `start` offsets `0` then `10`, stop when a page is empty or `start` reaches `data.count`, and emit jobs with `external_id` as the string position `id`, `title` from `name`, `locations` from `locations`, `team` from `department`, `posted_date`/`posted_at` from the posting epoch timestamp, `workplace_type` normalized from `workLocationOption`, and `url` resolved from `positionUrl` when present

### Requirement: Eightfold PCSX Detail Normalization
`fetch_detail` for `eightfold` SHALL call the public PCSX position details endpoint for the position `id` and `domain`, sanitize the description, and refine locations and workplace type without clearing list data.

#### Scenario: Detail enriches description while preserving list fields
- **WHEN** `fetch_detail` is called for an Eightfold job whose mocked `/api/pcsx/position_details` payload contains a description and structured location or workplace data
- **THEN** the returned job MUST have `detail_fetched == True`, non-empty sanitized `description_text` without HTML tags, refined deduplicated `locations`, and a workplace type that is never cleared by missing detail fields

### Requirement: Eightfold Unsupported Tenant Diagnostics
When an Eightfold tenant answers PCSX requests with HTTP 403 because PCSX is not enabled, the `eightfold` connector SHALL report a clear configuration error and MUST NOT scrape HTML or call the legacy apply API in this change.

#### Scenario: PCSX-disabled tenant fails with an actionable message
- **WHEN** `/api/pcsx/search` returns HTTP 403 for the configured `host` and `domain`
- **THEN** `check` MUST return `ok: false` and `list_jobs` MUST raise `ConnectorError` with a message naming the Eightfold host and domain and stating that PCSX search is unavailable or not enabled

### Requirement: Workday Tenant and Host Compatibility
The `workday` connector SHALL accept underscore tenant IDs by deriving a hyphenated DNS host label, SHALL support `wdN.myworkdaysite.com/recruiting/<tenant>/<site>` portals through an optional `host` config, and SHALL preserve existing `myworkdayjobs.com` behavior when `host` is absent.

#### Scenario: Underscore tenant maps to a hyphenated host label
- **WHEN** a Workday company is configured with `tenant: "vhr_genband"`, `wd_instance: "wd1"`, and `site: "ribboncareers"` without a `host`
- **THEN** list and detail requests MUST use `https://vhr-genband.wd1.myworkdayjobs.com/wday/cxs/vhr_genband/ribboncareers/...`, and `check` MUST use the same base host

#### Scenario: myworkdaysite host override is used for CXS and public posting URLs
- **WHEN** a Workday company is configured with `tenant: "guidewire"`, `wd_instance: "wd5"`, `site: "external"`, and `host: "wd5.myworkdaysite.com"`
- **THEN** CXS list and detail requests MUST use `https://wd5.myworkdaysite.com/wday/cxs/guidewire/external/...`, and generated public job URLs MUST keep the `/recruiting/guidewire/external` path prefix

### Requirement: Actionable Workday Configuration Errors
Workday health checks and ingestion SHALL report HTTP 422 or 404 responses as configuration errors that name the configured tenant, wd_instance, and site, so wrong portal values are easy to correct.

#### Scenario: Wrong Workday tenant or site produces a clear error
- **WHEN** the Workday CXS endpoint returns HTTP 422 or 404 for a configured tenant, wd_instance, and site during `check` or `list_jobs`
- **THEN** the error MUST include the HTTP status and identify `tenant`, `wd_instance`, and `site` as values to verify, `check` MUST return `ok: false` with that message, and an expedition MUST record it under `stats_json.errors[company_id]` while continuing other companies

### Requirement: Polite Non-JSON and Streaming HTTP Support
The HTTP client SHALL expose non-JSON text retrieval (`get_text`) and streaming byte retrieval (`stream_bytes`) that share the same per-host pacing, stateless cookie isolation, Cloudflare challenge fail-fast, `Retry-After` handling, and `ConnectorError(status_code=...)` reporting as JSON requests.

#### Scenario: Non-JSON text request enforces pacing and challenge fail-fast
- **WHEN** a connector calls `get_text` against an endpoint that sets cookies or returns HTTP 403/429 with `cf-mitigated: challenge`
- **THEN** the client MUST NOT store or resend response cookies, MUST make zero retries on a challenge response, and MUST raise `PortalChallengeError` with `status_code` set

#### Scenario: Streaming request yields response chunks without buffering full body
- **WHEN** a connector opens `stream_bytes` against a large XML or gzipped response and closes the stream early after reading enough sample data
- **THEN** the client MUST yield incremental byte chunks, close the underlying HTTP stream cleanly when exited, and raise `ConnectorError` with `status_code` on non-2xx HTTP responses

### Requirement: Eightfold Legacy Apply API Mode
The `eightfold` connector SHALL support an optional `api_mode` config field accepting `"pcsx"` (default) or `"apply_v2"`. When `api_mode` is `"apply_v2"`, it SHALL list positions from `/api/apply/v2/jobs` and fetch details from `/api/apply/v2/jobs/{id}` using `domain`, while keeping default PCSX behavior and HTTP 403 PCSX-disabled diagnostics unchanged when `api_mode` is omitted or `"pcsx"`.

#### Scenario: Legacy apply_v2 lists positions and paginates by start offset
- **WHEN** an `eightfold` company configured with `host`, `domain`, `api_mode: "apply_v2"`, and `max_pages: 2` calls `list_jobs` against mocked `/api/apply/v2/jobs` responses containing `positions` and `count`
- **THEN** the connector MUST request `start=0` and advance `start` by the returned page length until empty or `count` is reached, emitting normalized jobs with `external_id` as `str(id)`, `title` from `name`, deduplicated `locations`, `team` from `department`, `posted_date`/`posted_at` from `t_create` (or `t_update` when absent), `workplace_type` normalized from `work_location_option`, and `url` from `canonicalPositionUrl`

#### Scenario: Legacy apply_v2 detail enriches description without clearing list data
- **WHEN** `fetch_detail` is called in `apply_v2` mode for a job whose mocked `/api/apply/v2/jobs/{id}` payload includes `job_description`, locations, and `work_location_option`
- **THEN** the returned job MUST have `detail_fetched == True`, sanitized plain-text `description_text` without HTML tags, refined deduplicated `locations`, and a `workplace_type` that is never cleared by missing detail fields

#### Scenario: Invalid api_mode or default PCSX 403 produces actionable diagnostics
- **WHEN** `api_mode` is set to an unrecognized value, or `api_mode` is omitted/`"pcsx"` and `/api/pcsx/search` returns HTTP 403
- **THEN** an unrecognized `api_mode` MUST fail fast with an error naming the valid modes (`pcsx`, `apply_v2`), and default PCSX HTTP 403 MUST continue reporting that PCSX search is unavailable or not enabled without silently falling back to `apply_v2`

### Requirement: Rippling ATS Job Listing and Detail Normalization
The `rippling` connector SHALL list public jobs for a configured `slug` from `GET https://api.rippling.com/platform/api/ats/v2/board/{slug}/jobs` with zero-indexed pagination, deduplicate repeated multi-location rows by `id` while merging locations, and enrich descriptions, dates, locations, and compensation from `GET https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs/{id}`.

#### Scenario: Listing paginates v2 pages and merges duplicate multi-location rows
- **WHEN** a `rippling` company with `slug: "todyl-inc"` calls `list_jobs` against mocked v2 pages where the same job `id` appears multiple times with different `locations` entries
- **THEN** the connector MUST paginate using `page` and `pageSize` until `page + 1 >= totalPages` or an empty page is returned, emit a single `NormalizedJob` per unique `id`, merge all unique location strings into `locations`, populate `team` from `department.displayName` or `department.name`, preserve `url`, and normalize `workplace_type` without promoting mixed onsite/hybrid and remote locations to `"remote"`

#### Scenario: Detail joins company and role descriptions and parses timestamp and pay range
- **WHEN** `fetch_detail` is called for a Rippling job whose mocked v1 payload returns `description: {"company": "...", "role": "..."}`, `createdOn`, `workLocations`, and optional `payRangeDetails`
- **THEN** the returned job MUST have `detail_fetched == True`, sanitized plain-text `description_text` joining non-empty `company` and `role` sections, `posted_date` and UTC `posted_at` parsed from `createdOn`, merged deduplicated locations, and a non-empty `salary_raw` formatted when structured pay range bounds are present

#### Scenario: Missing or unknown Rippling board slug reports an actionable error
- **WHEN** Rippling returns HTTP 400 or 404 for a configured `slug`
- **THEN** `check` MUST return `ok: false` and `list_jobs` MUST raise `ConnectorError` naming the Rippling `slug` after a single attempt

### Requirement: Comeet Careers API Ingestion
The `comeet` connector SHALL fetch public positions and full details in a single request from `GET https://www.comeet.co/careers-api/2.0/company/{company_uid}/positions?token={token}&details=true` using configured `company_uid` and `token`.

#### Scenario: Single request normalizes full position details and flags detail_fetched
- **WHEN** a `comeet` company calls `list_jobs` against a mocked Comeet v2.0 JSON array containing positions with `uid`, `name`, `department`, `location`, `details` (`Description`, `Requirements`), `time_updated`, `workplace_type`, and `url_active_page`
- **THEN** the connector MUST emit one `NormalizedJob` per unique `uid` with `detail_fetched == True`, sanitized `description_text` joining all non-empty `details` sections, deduplicated locations, `team` from `department`, `posted_date`/`posted_at` from `time_updated`, normalized `workplace_type` (checking `workplace_type` before `location.is_remote`), and `url` from `url_active_page` (falling back to hosted page URLs)

#### Scenario: Comeet HTTP errors name fields to verify without leaking the full token
- **WHEN** Comeet returns HTTP 400, 401, 403, or 404 for a configured `company_uid` and `token`
- **THEN** `check` MUST return `ok: false` and `list_jobs` MUST raise `ConnectorError` identifying `company_uid` and `token` as values to verify without printing the full raw `token` string in the error message

### Requirement: UKG Pro Recruiting Job Listing and Detail Extraction
The `ukg_pro` connector SHALL list public opportunities via `POST https://{host}/{tenant}/JobBoard/{board_id}/JobBoardView/LoadSearchResults` with `Top`/`Skip` offset pagination, and SHALL enrich full job details via `GET` on `OpportunityDetail?opportunityId={id}` by decoding the embedded `CandidateOpportunityDetail({...})` JSON object with a strict JSON decoder rather than brittle DOM scraping.

#### Scenario: Search paginates LoadSearchResults and captures summary fields
- **WHEN** a `ukg_pro` company configured with `host`, `tenant`, `board_id`, `limit`, and `max_pages` calls `list_jobs` against mocked two-page `LoadSearchResults` responses
- **THEN** the connector MUST POST with `opportunitySearch.Top` and advancing `Skip` offsets until empty or `totalCount` is reached, emit one `NormalizedJob` per unique `Id`, extract locations from `Locations[].LocalizedName`, parse `PostedDate` into `posted_at`, normalize `JobLocationType`, and retain `BriefDescription` as initial fallback text

#### Scenario: Detail decodes CandidateOpportunityDetail JSON cleanly
- **WHEN** `fetch_detail` is called for a UKG Pro job whose mocked `OpportunityDetail` HTML contains `CandidateOpportunityDetail({...})` with `Description`, `Locations`, `PostedDate`, `JobLocationType`, and compensation fields
- **THEN** the connector MUST extract and decode the JSON object using `json.JSONDecoder().raw_decode()`, set `detail_fetched == True`, sanitize `Description` into `description_text`, merge refined locations, populate `salary_raw` when compensation/pay range fields are present, and update `posted_at` and `workplace_type` when provided

#### Scenario: Missing embedded detail object preserves BriefDescription or fails cleanly
- **WHEN** `OpportunityDetail` returns HTTP 200 without a parseable `CandidateOpportunityDetail` JSON object for a job that already has `BriefDescription` versus one without
- **THEN** the connector MUST preserve the sanitized `BriefDescription` text if present or raise an actionable `ConnectorError` naming the UKG Pro opportunity ID when no usable description exists

### Requirement: Google Careers XML Feed Streaming Ingestion
The `google_careers` connector SHALL stream the public Google Careers XML feed (`https://www.google.com/about/careers/applications/jobs/feed.xml` by default, overridable via `feed_url`) using incremental XML parsing with element clearing so full uncompressed feeds are not held in memory, honoring `query`, `employer`, and `max_jobs` config filters.

#### Scenario: Streaming parser normalizes job records, filters, and caps results
- **WHEN** a `google_careers` company calls `list_jobs` with configured `query`, `employer`, and `max_jobs` against a mocked XML `<jobs>` feed containing multiple `<job>` entries
- **THEN** the connector MUST parse `<job>` elements incrementally, clear processed elements, skip non-matching `employer` or `query` entries, stop once `max_jobs` matching jobs are collected, deduplicate by `<jobid>`, and emit each job with `detail_fetched == True`, sanitized `<description>` HTML text, `<url>`, `posted_date`/`posted_at` from `<published>`, `team` from `<employer>` and `<categories>/<category>`, deduplicated formatted `<locations>/<location>` entries, and `workplace_type` normalized from `<remote>`, `<isRemote>`, and `<isHybrid>`

#### Scenario: Health check confirms valid feed with bounded stream reading
- **WHEN** `check` runs for a `google_careers` company against a valid `<jobs>` XML feed stream
- **THEN** `check` MUST return `ok: true` with a sample count after reading only enough elements to confirm the feed structure and MUST close the stream early without downloading the entire feed

#### Scenario: Invalid XML or HTTP error returns an actionable error
- **WHEN** the Google Careers feed URL returns a non-2xx HTTP status or malformed XML
- **THEN** `check` MUST return `ok: false` and `list_jobs` MUST raise `ConnectorError` describing the feed fetch or XML parse failure without affecting other companies in an expedition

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
