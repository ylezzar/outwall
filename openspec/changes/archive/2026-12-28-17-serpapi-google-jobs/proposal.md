# Proposal

## Why

Outwall currently registers 13 public ATS connectors and seeds 56 companies, leaving 6 target employers uncovered because their direct career portals cannot be polled compliantly: Meta prohibits automated collection in `robots.txt` and uses a rotating GraphQL token; Keysight returns HTTP 403 with `cf-mitigated: challenge`; AMD drops standard HTTP/1.1 and HTTP/2 clients at the edge WAF; GitHub's `github.careers/api/jobs` returns HTML and its iCIMS API requires vendor credentials; and Molex and Siemens expose HTML-only Avature search. Rather than scraping HTML or bypassing bot gates, this change adds a compliant `serpapi_google_jobs` connector backed by SerpApi's official Google Jobs JSON API (`GET https://serpapi.com/search.json?engine=google_jobs`), paired with `.env`-only secret hygiene, quota-safe defaults for SerpApi's 250 searches/month free tier, and opt-in (`enabled: false`) seed entries for all 6 employers.

## What Changes

**In Scope:**
- **Settings & secret hygiene (`backend/src/outwall/config.py`, `backend/src/outwall/schemas.py`, `backend/src/outwall/api/routes_companies.py`, `.env.example`, `README.md`):**
  - Add `serpapi_api_key: str | None = None` to `Settings`, reading `OUTWALL_SERPAPI_API_KEY` exclusively from `.env` or environment variables.
  - Never read `api_key` from `connector_config_json`, SQLite, or `defaults.json`; reject any `api_key` field inside `serpapi_google_jobs` `connector_config_json` with HTTP `422` at the API boundary (including `PATCH` updates where `connector_type` is omitted) and raise `ConnectorError` inside the connector.
  - Defensively redact the raw API key and any `api_key=...` query substrings to `[redacted]` across `ConnectorError` messages, `HealthCheckResult.error`, `companies.last_error`, API responses, and logs.
  - Document `OUTWALL_SERPAPI_API_KEY`, free-tier quota math, and enabling the 6 disabled seed entries in `.env.example` and `README.md`.
- **SerpApi Google Jobs connector (`backend/src/outwall/connectors/serpapi_google_jobs.py`, `backend/src/outwall/connectors/__init__.py`):**
  - Register `serpapi_google_jobs` as the 14th connector type, routing all requests through `PoliteHttpClient.get_json(..., retry_429=False)`.
  - Fail fast with an actionable `ConnectorError` (`0` outbound HTTP requests) when `OUTWALL_SERPAPI_API_KEY` is unset or blank, preserving per-company fault isolation in expeditions.
  - Support `query` (required), `company_match` (optional case-insensitive word-boundary match supporting comma-separated aliases so `"AMD"` never false-matches `"Lambda"` and `"Meta"` never false-matches `"Metal"`), `location`, `gl`, `hl`, `chips` (e.g., `date_posted:week`), `max_pages` (default `1`, paginated via `serpapi_pagination.next_page_token` up to `max_pages`), and `min_refresh_hours` (optional per-company refresh cooldown).
  - Normalize `jobs_results[]` into `NormalizedJob`: `job_id` -> `external_id`, `title`, `location` -> `locations` / `location_raw`, `description` -> `description_text` with `detail_fetched = True` (`fetch_detail` is a no-op), `detected_extensions.posted_at` -> `posted_date` / `posted_at`, `detected_extensions.salary` -> `salary_raw`, `detected_extensions.work_from_home` -> `workplace_type` (`"remote"` when `True`), and first valid HTTP `apply_options[0].link` falling back to `share_link` -> `url`. Unlisted salaries stay `None`.
  - Treat SerpApi's `"Google hasn't returned any results"` JSON response as an empty list (`[]`, `check` returning `ok=True, sample_count=0`), while raising redacted `ConnectorError` for other SerpApi `"error"` payloads (such as invalid API key or exhausted credits).
- **Relative posted-date parsing (`backend/src/outwall/connectors/dates.py`):**
  - Extend `parse_posted_at` to parse Google Jobs relative strings without a leading `"Posted "` prefix (such as `"3 days ago"`, `"1 day ago"`, `"30+ days ago"`, `"12 hours ago"`, `"45 minutes ago"`, `"2 weeks ago"`, `"1 month ago"`, `"Today"`, and `"Yesterday"`) while preserving all existing Workday and absolute date formats.
- **Quota-safe per-company refresh cooldown (`backend/src/outwall/services/expedition.py`):**
  - Honor an optional `min_refresh_hours` setting in `connector_config_json`: skip companies that completed a successful (non-error, non-skipped) expedition fetch within the last `min_refresh_hours` hours with `0` outbound HTTP requests, recording skipped company IDs in `expeditions.stats_json["skipped_cooldown"]` without polluting `companies.last_error` or `stats_json["errors"]`. Health checks (`POST /api/v1/companies/check`, `/test`) never trigger or consume this cooldown.
- **Opt-in default seed catalog (`backend/seed/defaults.json`):**
  - Add 6 default entries (`amd`, `meta`, `github`, `keysight`, `molex`, `siemens`) on `serpapi_google_jobs` with `enabled: false`, `broad_portal: true`, `max_pages: 1`, `min_refresh_hours: 24`, `chips: "date_posted:week"`, `location: "United States"`, `gl: "us"`, `hl: "en"`, and explicit `query` and `company_match` values (totaling `62` seeded companies: `56` enabled and `6` opt-in disabled).
- **Web & Apple client parity:**
  - Extend `web/src/features/companies/connectorSchemas.ts`, `web/src/features/companies/CompanyFormModal.tsx`, and `web/src/features/companies/CompanyManagement.test.tsx` to all 14 connector types with typed guided fields for `serpapi_google_jobs` (omitting any `api_key` input, showing `.env` `OUTWALL_SERPAPI_API_KEY` guidance, validating required `query`, and rejecting `api_key` entered via `Advanced JSON`).
  - Add `"serpapi_google_jobs"` to `connectorTypes` in `apple/Packages/OutwallKit/Sources/OutwallUI/Views/ExpeditionsView.swift`.
- **Offline fixture tests & CI wiring:**
  - Add local JSON fixtures and unit/integration tests covering normalization, relative date parsing, `company_match` word-boundary/alias filtering, `next_page_token` pagination and `max_pages` cap, empty-result handling, missing API key fail-fast (`0` outbound requests), API key redaction across HTTP/network/JSON errors, `min_refresh_hours` cooldown skip/expiry/error-retry behavior, `api_key` rejection on `POST`/`PATCH`/`POST /test`, seed catalog assertions, Web modal tests, and Apple checks with zero live network calls in CI.

**Out of Scope:**
- Direct HTML scraping, WAF/Cloudflare/TLS-fingerprint bypasses, or rotating Meta GraphQL tokens.
- Storing SerpApi API keys in SQLite, `connector_config_json`, or `defaults.json`, or adding a UI secret-entry field for `OUTWALL_SERPAPI_API_KEY`.
- Career URL auto-fill (`POST /api/v1/companies/parse-url`) for `serpapi_google_jobs` (search-configured via the guided form, like `comeet`).
- Database schema changes, Alembic migrations, breaking OpenAPI contract changes, or changes to scoring, filtering, salary rules, or resume tailoring.

## Capabilities

### New Capabilities
<!-- None: all additions extend existing ingestion, API, and web capabilities. -->

### Modified Capabilities
- `ats-ingestion`: extend the connector registry and offline fixture coverage from 13 to 14 types; extend relative posted-date parsing for Google Jobs strings; add `serpapi_google_jobs` ingestion/normalization, secret hygiene/redaction, and per-company expedition refresh cooldown requirements.
- `expedition-api`: add opt-in disabled `serpapi_google_jobs` seed entries for AMD, Meta, GitHub, Keysight, Molex, and Siemens (totaling 62 seeded companies); reconcile the catalog policy for blocked direct portals versus compliant API-backed connectors; reject `api_key` keys in `serpapi_google_jobs` `connector_config_json` with HTTP `422`.
- `scout-hq-web-app`: extend the guided add/edit company modal from 13 to 14 connector types with typed fields, `.env` secret guidance, required `query` validation, and `api_key` rejection for `serpapi_google_jobs`.

## Impact

- **Backend:** updates to `backend/src/outwall/config.py`, `backend/src/outwall/schemas.py`, `backend/src/outwall/api/routes_companies.py`, `backend/src/outwall/connectors/__init__.py`, `backend/src/outwall/connectors/dates.py`, `backend/src/outwall/services/expedition.py`, and `backend/seed/defaults.json`; new `backend/src/outwall/connectors/serpapi_google_jobs.py`; new offline fixtures and tests in `backend/tests/fixtures/connectors/`, `backend/tests/test_connectors.py`, `backend/tests/test_posted_dates.py`, `backend/tests/test_schema_and_seed.py`, and `backend/tests/test_api_integration.py`.
- **Web:** `web/src/features/companies/connectorSchemas.ts`, `web/src/features/companies/CompanyFormModal.tsx`, and `web/src/features/companies/CompanyManagement.test.tsx`.
- **Apple:** `apple/Packages/OutwallKit/Sources/OutwallUI/Views/ExpeditionsView.swift` adds `"serpapi_google_jobs"` to `connectorTypes`; generated Swift API client types are unchanged.
- **Docs & Env:** `.env.example` and `README.md`.
- **API and database:** no database schema changes, no Alembic migrations, and no breaking OpenAPI changes. `ExpeditionStats` remains unchanged (`skipped_cooldown` is recorded inside `expeditions.stats_json` without modifying the OpenAPI model).
