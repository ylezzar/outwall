# Design

## Context

See [proposal.md](proposal.md) for motivation and scope. Outwall currently registers 13 public ATS connectors and seeds 56 companies in `backend/seed/defaults.json`. Six target employers remain excluded from direct polling because their portals block, challenge, disallow, or omit open JSON APIs:

| Company | Direct Portal Status | Why Direct Polling Was Rejected | Compliant Route |
| --- | --- | --- | --- |
| AMD | `careers.amd.com/api/jobs` | Drops standard HTTP/1.1 & HTTP/2 clients at edge WAF | `serpapi_google_jobs` (`enabled: false`) |
| Meta | GraphQL / careers site | `robots.txt` prohibits automated collection; rotating token | `serpapi_google_jobs` (`enabled: false`) |
| GitHub | `github.careers/api/jobs` | Returns HTML; iCIMS API requires vendor credentials | `serpapi_google_jobs` (`enabled: false`) |
| Keysight | `jobs.keysight.com/api/jobs` | HTTP `403` with `cf-mitigated: challenge` | `serpapi_google_jobs` (`enabled: false`) |
| Molex | Avature careers | HTML-only public search | `serpapi_google_jobs` (`enabled: false`) |
| Siemens | Avature careers | HTML-only public search | `serpapi_google_jobs` (`enabled: false`) |

`PoliteHttpClient` (`backend/src/outwall/connectors/http_client.py`) already handles per-host pacing, stateless cookie isolation, Cloudflare challenge fail-fast, `Retry-After` parsing, and `ConnectorError(status_code=...)`. SerpApi's official Google Jobs endpoint (`GET https://serpapi.com/search.json?engine=google_jobs`) returns structured JSON with full job descriptions and `detected_extensions` (`posted_at`, `salary`, `work_from_home`) in a single request per page, with a 250 searches/month free tier.

## Goals / Non-Goals

**Goals:**
- Provide compliant access to AMD, Meta, GitHub, Keysight, Molex, and Siemens via SerpApi's official Google Jobs JSON API without scraping or bypassing bot gates.
- Enforce strict `.env`-only secret hygiene (`OUTWALL_SERPAPI_API_KEY`) with API-boundary rejection of `api_key` in `connector_config_json` and defensive redaction on every error path.
- Protect SerpApi's free-tier quota (`250` searches/month): with `max_pages: 1` and `min_refresh_hours: 24`, running all 6 enabled companies once daily uses `6 × 1 × 30 = 180` searches/month, leaving headroom for manual tests and retries.
- Preserve Web and Apple client parity with zero database schema migrations and zero breaking OpenAPI changes.

**Non-Goals:**
- Direct HTML scraping, TLS fingerprinting, browser impersonation, or WAF/Cloudflare bypasses.
- Storing `api_key` in SQLite, `connector_config_json`, `defaults.json`, or adding a UI secret input field.
- URL auto-fill (`POST /api/v1/companies/parse-url`) for `serpapi_google_jobs`.
- Changes to database tables, Alembic migrations, scoring, filtering, salary rules, or resume tailoring.

## Data Boundary: Shared Ingestion vs. User-Scoped Tables

- **Shared Ingestion tables (unchanged schemas):**
  - `companies`: receives 6 additive disabled default rows (`amd`, `meta`, `github`, `keysight`, `molex`, `siemens`) via `seed_defaults`; existing rows are never overwritten.
  - `jobs`: stores normalized postings emitted by `serpapi_google_jobs` using existing columns (`external_id`, `title`, `location_raw`, `locations_json`, `team`, `url`, `posted_date`, `posted_at`, `description_text`, `salary_raw`, `workplace_type`).
  - `expeditions`: records funnel telemetry, `errors`, and an additive `skipped_cooldown` list inside `stats_json` (without altering the `ExpeditionStats` OpenAPI schema).
- **User-Scoped tables (untouched, `user_id` FK scoped):**
  - `users`, `territories`, `dossiers`, `user_schedules`, `user_job_states`, `tailor_sessions`.

## Decisions

### 1. Settings, Secret Validation, and Defensive Redaction
- **Settings (`backend/src/outwall/config.py`):** add `serpapi_api_key: str | None = None` under `Settings` (with `env_prefix="OUTWALL_"`, it reads `OUTWALL_SERPAPI_API_KEY` from `.env` or environment variables).
- **Connector DI:** `SerpApiGoogleJobsConnector.__init__` accepts optional `api_key: str | None = None`, defaulting to `get_settings().serpapi_api_key` when omitted so offline unit tests can pass synthetic keys cleanly without mutating global cached settings.
- **Reject `api_key` in `connector_config_json`:**
  - In `backend/src/outwall/schemas.py`, reject any case-insensitive `api_key` key inside `connector_config_json` when `connector_type == "serpapi_google_jobs"` on `CompanyCreate`, `CompanyUpdate`, and `CompanyTestRequest` (HTTP `422` directing users to `OUTWALL_SERPAPI_API_KEY` in `.env`).
  - In `backend/src/outwall/api/routes_companies.py` (`update_company`), also validate against the *resolved* `connector_type` (`payload.connector_type or company.connector_type`) so `PATCH /api/v1/companies/{id}` cannot slip `api_key` into an existing `serpapi_google_jobs` record when `connector_type` is omitted from the request body.
  - Inside `SerpApiGoogleJobsConnector`, raise `ConnectorError` if `"api_key"` is present in `self.config` as defense-in-depth (e.g., direct DB inserts or internal calls).
- **Redaction helper (`_redact_api_key(message, api_key)`):**
  - Replaces any exact non-empty `api_key` occurrence with `[redacted]` AND applies a regex replacing `api_key=[^&\s'"]+` (case-insensitive) with `api_key=[redacted]` so URL-encoded keys or exception strings from `httpx` never leak.
  - Applied to every raised `ConnectorError` and every `HealthCheckResult.error`.
  - **Alternative rejected:** passing `api_key` in `connector_config_json` (like Comeet's public widget token) would store a private billed credential in SQLite, expose it in `GET /api/v1/companies`, and risk accidental commits in exports/backups.

### 2. SerpApi Google Jobs Request, Pagination, and Normalization
- **Endpoint & transport:** `GET https://serpapi.com/search.json` via `self.http_client.get_json(..., params=params, retry_429=False, bypass_circuit=bypass_circuit)`. Setting `retry_429=False` avoids burning extra quota or stalling expeditions on rate-limit responses.
- **Query params:**
  - Required: `engine="google_jobs"`, `q=<query>`, `api_key=<env key>`.
  - Optional (included only when non-empty): `location`, `gl`, `hl`, `chips`, `next_page_token`.
- **Pagination:**
  - `max_pages` defaults to `1` and is clamped to `1..10` to guard against accidental runaway credit spend.
  - Advance using `serpapi_pagination.next_page_token` until `pages_fetched >= max_pages`, the token is missing/blank, or the token was already seen (loop guard).
- **Empty results vs. API errors:**
  - SerpApi returns HTTP 200 with `{"error": "Google hasn't returned any results for this query."}` when no jobs match. Treat `"hasn't returned any results"` (case-insensitive) as `[]` in `list_jobs` and `HealthCheckResult(ok=True, sample_count=0)` in `check`.
  - Any other non-empty `"error"` field raises a redacted `ConnectorError`.
- **Field mapping (`jobs_results[]` -> `NormalizedJob`):**

| SerpApi Field | `NormalizedJob` Field | Notes |
| --- | --- | --- |
| `job_id` | `external_id` | Deduplicated across pages; skip rows with blank `job_id` |
| `title` | `title` | Trimmed string |
| `location` | `location_raw`, `locations` | `[location]` when non-empty, else `[]` |
| `description` | `description_text` | Plain text (`html_to_text` safe pass-through); `detail_fetched = True` |
| `detected_extensions.posted_at` | `posted_date`, `posted_at` | Raw string kept; UTC timestamp via `parse_posted_at` |
| `detected_extensions.salary` | `salary_raw` | `None` when absent (unlisted salaries always preserved) |
| `detected_extensions.work_from_home` | `workplace_type` | `"remote"` when strictly `True`, else `None` |
| `apply_options[].link` / `share_link` | `url` | First `apply_options` entry with `http` link; fallback to `share_link` |
| `company_name`, `via`, `extensions` | `raw_metadata` | `team` stays `None` (Google Jobs lacks structured team/department) |

- **`fetch_detail`:** no-op setting `job.detail_fetched = True` (`0` HTTP requests), because Google Jobs returns full descriptions in `jobs_results[]`.

### 3. Strict Word-Boundary `company_match` Filtering
- `company_match` accepts a string (comma-separated aliases such as `"AMD, Advanced Micro Devices"`) or list of strings.
- Each alias is compiled as `re.compile(rf"(?<!\w){re.escape(alias)}(?!\w)", re.IGNORECASE)` and matched against `row.get("company_name")`.
- Why word boundaries instead of plain substring? Plain `"amd" in name.lower()` false-matches `"Lambda"` and `"Amdocs"`; plain `"meta"` false-matches `"Metal"` and `"MetLife"`-adjacent terms. Word boundaries accept `"AMD"`, `"AMD (Advanced Micro Devices)"`, and `"Meta Platforms, Inc."` while rejecting partial-word collisions.
- When `company_match` is blank/omitted, all returned rows pass.

### 4. Relative Posted-Date Parsing (`backend/src/outwall/connectors/dates.py`)
- Extend the relative regex in `parse_posted_at` so `"posted "` is optional and support:
  - `today`, `yesterday` (resolved to UTC `00:00:00Z` of that calendar date)
  - `(\d+)\+?\s+(minute|hour|day|week|month)s?\s+ago`
  - `minute(s)` / `hour(s)`: subtract `timedelta(minutes=n)` / `timedelta(hours=n)` from `anchor`
  - `day(s)`: subtract `timedelta(days=n)` from UTC midnight `base`
  - `week(s)`: subtract `timedelta(days=7 * n)` from UTC midnight `base`
  - `month(s)`: subtract `timedelta(days=30 * n)` from UTC midnight `base`
- Preserves exact backward compatibility with all existing Workday `"Posted Today"`, `"Posted 2 Days Ago"`, and `"Posted 30+ Days Ago"` behaviors.

### 5. Per-Company Expedition Refresh Cooldown (`min_refresh_hours`)
- **Why not rely on `company.last_checked_at`?** `POST /api/v1/companies/check` updates `company.last_checked_at` without ingesting jobs. Checking `last_checked_at` would let a manual health check silently suppress the next expedition for 24 hours.
- **Decision:** In `backend/src/outwall/services/expedition.py`, when a company's `connector_config_json` defines a positive numeric `min_refresh_hours`:
  - Query recent completed `Expedition` rows ordered by `finished_at.desc()` (limiting scan safely) and find the newest row where `company.id` is in `company_ids_json`, NOT in `stats_json.get("errors", {})`, and NOT in `stats_json.get("skipped_cooldown", [])`.
  - Normalize SQLite naive timestamps to UTC (`dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)`) before subtracting from `now`.
  - If `(now - last_success_at) < timedelta(hours=min_refresh_hours)`, skip `connector.list_jobs()`, append `company.id` to `skipped_cooldown`, and continue without touching `company.last_error` or `stats_json["errors"]`.
- **OpenAPI compatibility:** Store `skipped_cooldown: list[str]` in `expeditions.stats_json` without adding a required field to `ExpeditionStats`, keeping `docs/openapi.json` and generated TypeScript/Swift clients unchanged.

### 6. Default Seed Catalog (`56 -> 62` companies)
All 6 entries use `connector_type: "serpapi_google_jobs"`, `broad_portal: true`, `enabled: false`, `max_pages: 1`, `min_refresh_hours: 24`, `location: "United States"`, `gl: "us"`, `hl: "en"`, `chips: "date_posted:week"`, and NO `api_key`:

| `id` | `name` | `query` | `company_match` |
| --- | --- | --- | --- |
| `amd` | `AMD` | `AMD software engineer` | `AMD, Advanced Micro Devices` |
| `meta` | `Meta` | `Meta software engineer` | `Meta, Meta Platforms` |
| `github` | `GitHub` | `GitHub software engineer` | `GitHub` |
| `keysight` | `Keysight` | `Keysight software engineer` | `Keysight, Keysight Technologies` |
| `molex` | `Molex` | `Molex software engineer` | `Molex` |
| `siemens` | `Siemens` | `Siemens software engineer` | `Siemens` |

Users can edit `location`, `gl`, `query`, `chips`, `max_pages`, or `min_refresh_hours` (e.g., `"Canada"` / `"ca"`) in the Edit Company modal after setting `OUTWALL_SERPAPI_API_KEY` and toggling the company on.

### 7. Web & Apple Client Parity (No URL Auto-Fill)
- **Web:** extend `ConnectorType`, `CONNECTOR_OPTIONS`, `getDefaultConnectorConfig`, `validateCompanyDraft` (requiring `query` and rejecting any `api_key` key in config), and `CompanyFormModal.tsx` (guided fields for `query`, `company_match`, `location`, `gl`, `hl`, `chips`, `max_pages`, `min_refresh_hours`, `.env` secret helper note, NO `api_key` input, default `broad_portal = true` in create mode).
- **Apple:** add `"serpapi_google_jobs"` to `connectorTypes` in `apple/Packages/OutwallKit/Sources/OutwallUI/Views/ExpeditionsView.swift`.
- **URL parser:** intentionally excluded because `serpapi_google_jobs` is search-configured rather than tied to a single ATS board URL (same pattern as `comeet`).

## Failure Modes & Idempotency Guarantees

- **Missing `OUTWALL_SERPAPI_API_KEY`:** Fails fast before any HTTP call with an actionable `ConnectorError`; other companies in the expedition proceed unaffected.
- **HTTP 401/403/429/5xx or network timeout:** `retry_429=False` prevents retry storms; all errors are redacted before raising, storing in `companies.last_error`, or returning in API responses.
- **Repeated/stale `next_page_token`:** Tracked in a `seen_tokens: set[str]` so pagination terminates immediately instead of looping and draining credits.
- **Cooldown error recovery:** Failed expedition runs are excluded from the cooldown lookup, so fixing an invalid key or transient outage allows immediate retry on the next run.
- **Ingestion & seed idempotency:** Re-running expeditions deduplicates on `(company_id, external_id)` and preserves `saved`/`applied`/`dismissed`/`scored` triage states. `seed_defaults` inserts only missing company IDs, never overwriting local edits or re-enabling/disabling user toggles.

## Risks / Trade-offs

- [Free-tier quota is 250 searches/month] -> Default to `enabled: false`, `max_pages: 1`, `chips: "date_posted:week"`, `min_refresh_hours: 24`, and `retry_429=False`.
- [Google Jobs aggregator results vary by query/location and omit structured team names] -> Default queries target software engineering in `"United States"` with `company_match` word-boundary filtering; users can customize queries/locations freely; `team` stays `None` and `company_name`/`via` remain in `raw_metadata`.
- [Seed count tests hard-code `56` / `57`] -> Update to `62` / `63` with explicit disabled/no-secret assertions in `test_schema_and_seed.py` and `test_api_integration.py`.
- [Existing Slice 16 spec text previously excluded AMD/Meta/GitHub/Keysight/Molex/Siemens] -> Explicitly reconciled in this change's `expedition-api` spec delta.

## Migration Plan

1. No database schema migration required.
2. Fresh installs seed 62 companies (56 enabled + 6 disabled `serpapi_google_jobs` entries). Existing installs gain the 6 disabled entries additively on next startup `seed_defaults` run without touching existing rows.
3. Rollback: disable the 6 entries or revert code and seed additions; zero schema changes to undo.
