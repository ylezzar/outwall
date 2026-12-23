# Spec Delta

## MODIFIED Requirements

### Requirement: Pluggable Public ATS Connector Registry
The system SHALL support a registry of public ATS connectors covering `apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`, `oracle_recruiting`, and `eightfold`, each implementing `check`, `list_jobs`, and `fetch_detail`.

#### Scenario: Unknown connector type is rejected
- **WHEN** a user registers or invokes a company configured with an unsupported `connector_type`
- **THEN** the service MUST return a clear validation error (`422` on API creation, structured error on expedition run) without crashing other companies

### Requirement: Offline Fixture Test Coverage
All ATS connectors MUST have automated unit tests driven by recorded/mocked JSON payloads with zero live network access in CI.

#### Scenario: Connector parser tests execute offline
- **WHEN** the test suite runs with outbound network disabled
- **THEN** all 9 connector parsers and `fetch_detail` extractors MUST pass against local JSON fixtures

## ADDED Requirements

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
