# ats-ingestion Specification

## Purpose

Provide reliable, idempotent ingestion and health-checking of job postings from supported public ATS portals without brittle browser scraping or bot-gate bypassing.

## Requirements

### Requirement: Pluggable Public ATS Connector Registry
The system SHALL support a registry of public ATS connectors covering `apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, and `smartrecruiters`, each implementing `check`, `list_jobs`, and `fetch_detail`.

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
An error on one company's ATS portal MUST NOT abort an expedition across remaining enabled companies.

#### Scenario: One portal returns HTTP 403 or times out during an expedition
- **WHEN** an expedition runs across multiple enabled companies and one portal returns HTTP 403 or times out
- **THEN** the expedition MUST record the company-scoped error in `expeditions.stats_json.errors`, update `companies.last_error`, and continue processing all remaining companies

### Requirement: Offline Fixture Test Coverage
All ATS connectors MUST have automated unit tests driven by recorded/mocked JSON payloads with zero live network access in CI.

#### Scenario: Connector parser tests execute offline
- **WHEN** the test suite runs with outbound network disabled
- **THEN** all 7 connector parsers and `fetch_detail` extractors MUST pass against local JSON fixtures
