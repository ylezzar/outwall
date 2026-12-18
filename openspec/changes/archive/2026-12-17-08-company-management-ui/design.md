# Design

## Context

See `proposal.md` for motivation and scope. Existing backend CRUD endpoints (`GET/POST /api/v1/companies`, `PATCH/DELETE /api/v1/companies/{id}`, `POST /api/v1/companies/check`) already exist in `backend/src/outwall/api/routes_companies.py`, and all 7 public ATS connectors (`apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`) implement `check(*, bypass_circuit: bool = False) -> HealthCheckResult`. However, the Web/PWA UI (`web/src/features/expeditions/ExpeditionsPage.tsx`) only exposes `Check Sources` and an `Enabled`/`Disabled` switch.

**Shared Ingestion Catalog vs. User-Scoped Tables:**
- **Shared Ingestion Tables (no `user_id` column):** `companies` and `jobs` (`jobs.company_id -> companies.id` with `ON DELETE CASCADE` and ORM `cascade="all, delete-orphan"`).
- **User-Scoped Tables (`user_id` FK):** `user_job_states` and `tailor_sessions` reference `jobs.id` with `ON DELETE CASCADE` / `cascade="all, delete-orphan"`, alongside `territories`, `dossiers`, `scoring_queue_items`, `scoring_worker_state`, and `user_schedules`.
- Because `companies` is part of the Shared Ingestion Catalog, deleting a `Company` cascades across `companies -> jobs -> user_job_states / tailor_sessions` for all users. The UI must therefore surface an explicit cascade warning before issuing `DELETE /api/v1/companies/{id}`.
- Neither `POST /api/v1/companies/test` nor `POST /api/v1/companies/parse-url` reads or writes any database table; zero Alembic migrations are needed.

## Goals / Non-Goals

**Goals:**
- Provide stateless, DB-free backend validation (`POST /api/v1/companies/test`) and deterministic offline ATS URL parsing (`POST /api/v1/companies/parse-url`) that reuse `CONNECTOR_REGISTRY` and existing connector `check()` implementations.
- Expose a guided, zero-JSON-by-default portal management experience inside `/expeditions` (`Company ATS Sources`) with full Add/Test/Edit/Toggle/Check/Delete workflows while preserving existing 5-tab navigation (`Flare Feed`, `Expeditions`, `Territories`, `Dossier`, `Settings`) and all existing `ExpeditionsPage` test assertions.
- Keep `docs/openapi.json`, `web/src/api/generated.ts`, and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/` synchronized with zero drift across CI jobs.

**Non-Goals:**
- Fetching live HTML pages or scraping external domains to resolve custom career URLs.
- Adding new ATS connector types or modifying Stage-2/Stage-3 filtering and scoring logic.
- Building native SwiftUI company-management screens (only generated OpenAPI Swift DTOs/operations are updated).

## Decisions

### 1. Route Ordering and Stateless Execution in `routes_companies.py`
- **Decision:** Add `CompanyTestRequest`, `CompanyTestResponse`, `CompanyUrlParseRequest`, and `CompanyUrlParseResponse` to `backend/src/outwall/schemas.py`. Register `POST /api/v1/companies/test` and `POST /api/v1/companies/parse-url` before `PATCH /{company_id}` and `DELETE /{company_id}` in `backend/src/outwall/api/routes_companies.py`.
- **`/test` implementation:** Inject `http_client: PoliteHttpClient = Depends(get_http_client)` without injecting `db: Session`, instantiate the connector via `get_connector(..., company_id="__preview__", ...)`, and call `connector.check(bypass_circuit=True)`. Catch `UnsupportedConnectorError` and unexpected exceptions into `CompanyTestResponse(ok=False, sample_count=0, note=..., error=str(exc))` while letting Pydantic return `422` for unsupported `connector_type`.
- **Rationale / Alternatives:** Returning `{ok: false, error: ...}` with `200 OK` on ATS reachability or missing config fields (rather than `400`/`502`) mirrors `POST /api/v1/companies/check` and lets the modal render consistent inline green/red test diagnostics without conflating connector errors with malformed HTTP requests.

### 2. Deterministic Offline Career URL Parser (`company_url_parser.py`)
- **Decision:** Implement `parse_company_career_url(raw_url: str) -> ParsedCompanyDraft` in `backend/src/outwall/services/company_url_parser.py` using `urllib.parse.urlparse`, `parse_qs`, and compiled host/path regexes—strictly offline.
- **URL Normalization & Validation:** Strip whitespace; reject empty input or non-`http`/`https` schemes (such as `ftp://` or `javascript:`); prepend `https://` only when no `scheme://` is present. Raise `ValueError` (mapped to `HTTPException(422, detail=...)` in `routes_companies.py`) when the host or required path segment does not match any of the 7 supported ATS patterns.
- **Per-ATS Matching Rules:**
  - **Greenhouse:** `boards.greenhouse.io/<token>`, `job-boards.greenhouse.io/<token>`, or `/embed/job_board?for=<token>` -> `{ "board_token": token }`, `broad_portal: false`.
  - **Lever:** `jobs.lever.co/<site>` -> `{ "site": site }`, `broad_portal: false`.
  - **Ashby:** `jobs.ashbyhq.com/<job_board_name>` -> `{ "job_board_name": board_name }`, `broad_portal: false`.
  - **SmartRecruiters:** `jobs.smartrecruiters.com/<company_identifier>` or `careers.smartrecruiters.com/<company_identifier>` -> `{ "company_identifier": company_identifier }`, `broad_portal: false`.
  - **Workday:** `https://<tenant>.<wd_instance>.myworkdayjobs.com/(?:<locale>/)?<site>` (ignoring trailing `/job/...` or `/details/...` subpaths) -> `{ "tenant": tenant, "wd_instance": wd_instance, "site": site, "search_text": "", "limit": 20, "max_pages": 2 }`, `broad_portal: false`.
    - **Locale disambiguation:** Match the optional locale segment strictly against BCP-47 `^[a-z]{2}(?:-[a-zA-Z]{2})?$` (e.g., `en-US`, `fr-CA`, `en`) rather than a greedy `[a-z-]+/` pattern, so a lowercase site path like `/careers/job/123` never misparses `careers` as a locale and `job` as `site`.
  - **Apple:** `jobs.apple.com` (extracting optional locale segment such as `/en-us/` and `?search=` query terms, defaulting to `locale: "en-us"`, `queries: ["systems"]`, `max_pages: 2`) -> `broad_portal: true`.
  - **Amazon:** `amazon.jobs` or `www.amazon.jobs` (extracting optional `?base_query=`, defaulting to `query: ""`, `max_pages: 2`, `result_limit: 100`) -> `broad_portal: true`.
- **Slug & Name Derivation:** Derive `name` by humanizing CamelCase/hyphen/underscore boundaries (e.g., `AristaNetworks` -> `Arista Networks`, `nvidia` -> `Nvidia`) and derive `id` via `slugify_company_id()` guaranteeing conformance to `CompanyCreate.id`'s `^[a-z0-9][a-z0-9_-]*$` regex.
- **Alternatives Considered:** Regex-only parsing in the frontend was rejected so Swift, CLI, and Web clients share one authoritative, OpenAPI-documented parser tested in pytest.

### 3. Frontend Architecture (`web/src/features/companies/` inside `/expeditions`)
- **Decision:** Keep `/expeditions` as the home for `Company ATS Sources` (preserving the 5-tab `AppShell` navigation bar) and extract modular UI components under `web/src/features/companies/`:
  - `connectorSchemas.ts`: Defines typed field metadata, defaults, `slugifyCompanyId()`, `COMPANY_ID_PATTERN` (`^[a-z0-9][a-z0-9_-]*$`), Workday `wd_instance` presets (`wd1`, `wd3`, `wd5`, `wd503`) with custom-value preservation, Apple comma/tag `queries` parsing (`string[]`), and lossless bidirectional sync between typed fields and `Advanced JSON` (preserving unknown keys such as `applied_facets`, `filters`, or `country`).
  - `CompanySourcesSection.tsx`: Replaces the inline list in `ExpeditionsPage.tsx`, adding the `Add Company` button, `id` monospace pill, `Broad Portal` badge, formatted `last_checked_at` timestamp (`"Never checked"` fallback), explicit health pill (`OK` / `Error` with `title` tooltip + accessible description / `Unchecked`), per-row `Check`, `Enabled` switch, `Edit`, and `Delete`.
  - `CompanyFormModal.tsx`: Accessible `role="dialog"` modal supporting both Create and Edit modes:
    - Quick Paste Career URL bar + `Auto-Fill` (`useParseCompanyUrl`), updating `name`, `id` (only in Create mode), `connector_type`, `broad_portal`, and typed connector fields without discarding user inputs on `422`.
    - Guided Connector Form switching typed inputs dynamically per `connector_type`, plus an `Advanced JSON` toggle validating JSON syntax before Test or Save.
    - Auto-derived `id` slug from `name` on Create until the user edits `id` directly; locked/disabled `id` on Edit.
    - Inline `Test Connection` button (`useTestCompany`) displaying emerald (`sample_count`, `note`) or crimson (`error`) results without persisting.
  - `DeleteCompanyDialog.tsx`: Accessible `role="dialog"` confirmation dialog naming the company and warning clearly that deleting it cascades and removes its ingested jobs (`useDeleteCompany`).
- **Rationale / Alternatives:** Adding a 6th top-level route would crowd the mobile `grid-cols-5` bottom nav bar and break `AppShell.test.tsx` layout expectations; upgrading the dedicated `Company ATS Sources` section in `/expeditions` gives immediate single-page access alongside expedition launching and source health checks.

### 4. Failure Modes & Idempotency Guarantees
- **`POST /api/v1/companies/parse-url`:** Pure and idempotent; repeated calls with the same URL produce identical drafts, and malformed/unsupported URLs fail deterministically with `422`.
- **`POST /api/v1/companies/test`:** Stateless and idempotent with zero DB writes; `bypass_circuit=True` probes the portal once while Workday's `retry_429=False` prevents retry amplification during pre-save validation.
- **`POST /api/v1/companies`:** Duplicate `id` returns `409 Conflict`, surfaced inline inside `CompanyFormModal` without losing user-entered fields.
- **`PATCH /api/v1/companies/{id}` & `DELETE /api/v1/companies/{id}`:** Missing IDs return `404 Not Found`; modal/dialog buttons are disabled while mutations are pending to prevent duplicate submissions. On successful delete, `useDeleteCompany` invalidates `["companies"]` and `["jobs"]`, and `ExpeditionsPage` prunes the deleted `id` from `selectedCompanyIds`.

### 5. Multi-Client OpenAPI Contract Synchronization
- **Decision:** Run `make openapi`, `make web-types`, and `make apple-types` whenever backend schemas or routes change, ensuring `docs/openapi.json`, `web/src/api/generated.ts`, and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/` pass all CI drift checks (`make check`, `make web-check`, `make apple-check`).

## Risks / Trade-offs

- **Custom Corporate Career Domains (e.g. `careers.stripe.com`):** → Pure offline URL parsing rejects unrecognized custom domains with a `422` explaining the supported ATS URL formats rather than fetching external HTML; users can still select the connector type and enter the board token directly via the Guided Connector Form.
- **Workday `wd_instance` Variety Beyond `wd1`/`wd3`/`wd5`/`wd503`:** → Preserving custom `wd_instance` values parsed from URLs (or edited in `Advanced JSON`) as an option in the selector ensures unusual instances (e.g., `wd12`) still round-trip cleanly without silent overwriting.
- **Extra Keys in Seeded/Custom `connector_config_json` (e.g. `applied_facets`, `filters`, `sort`):** → Merging guided field edits on top of the existing `connector_config_json` object preserves non-guided keys across both Guided Form edits and `Advanced JSON` edits.
