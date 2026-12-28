# Spec Delta

## Purpose

Extend Outwall's public ATS ingestion registry and HTTP client to cover legacy Eightfold `apply_v2`, Rippling, Comeet, UKG Pro Recruiting, and the Google Careers XML feed while maintaining polite rate limiting, compliant fail-fast error handling, and offline fixture test coverage.

## MODIFIED Requirements

### Requirement: Pluggable Public ATS Connector Registry
The system SHALL support a registry of public ATS connectors covering `apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`, `oracle_recruiting`, `eightfold`, `rippling`, `comeet`, `ukg_pro`, and `google_careers`, each implementing `check`, `list_jobs`, and `fetch_detail`.

#### Scenario: Unknown connector type is rejected
- **WHEN** a user registers or invokes a company configured with an unsupported `connector_type`
- **THEN** the service MUST return a clear validation error (`422` on API creation, structured error on expedition run) without crashing other companies

### Requirement: Offline Fixture Test Coverage
All ATS connectors MUST have automated unit tests driven by recorded/mocked JSON, HTML, or XML payloads with zero live network access in CI.

#### Scenario: Connector parser tests execute offline
- **WHEN** the test suite runs with outbound network disabled
- **THEN** all 13 connector parsers, including Eightfold `apply_v2` legacy mode, and `fetch_detail` extractors MUST pass against local fixtures

## ADDED Requirements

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
