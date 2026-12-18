# Proposal

## Why

Managing tracked ATS company portals in Outwall currently requires calling `POST /api/v1/companies` or `DELETE /api/v1/companies/{id}` via `curl` and hand-authoring connector-specific JSON blobs (`board_token`, `site`, `job_board_name`, `company_identifier`, Workday `tenant`/`wd_instance`/`site`, Apple `locale`/`queries`, Amazon `query`/`result_limit`). Upgrading the Web/PWA UI with guided portal CRUD, pre-save live connectivity testing, and deterministic career URL auto-fill lets users add, test, edit, toggle, and remove tracked ATS portals safely without leaving Scout HQ.

## What Changes

Introduce **08-company-management-ui** — two stateless backend helper endpoints (`POST /api/v1/companies/test` and `POST /api/v1/companies/parse-url`) paired with full company portal lifecycle management inside the Scout HQ Web/PWA `Expeditions & Sources` view:

**In Scope:**
- **Stateless Pre-Save Connection Test (`POST /api/v1/companies/test`):** Accepts `{connector_type, connector_config_json}` and executes the connector's `check(bypass_circuit=True)` without reading or writing database records, returning `{ok, sample_count, note, error}` so users can validate configurations before saving.
- **Deterministic Career URL Auto-Fill Parser (`POST /api/v1/companies/parse-url`):** Accepts `{url}` and deterministically parses known public ATS career URLs offline (zero outbound HTTP requests) into a pre-filled draft `{id, name, connector_type, connector_config_json, broad_portal}` covering Greenhouse (`boards.greenhouse.io/<token>`, `job-boards.greenhouse.io/<token>`), Lever (`jobs.lever.co/<site>`), Ashby (`jobs.ashbyhq.com/<job_board_name>`), SmartRecruiters (`jobs.smartrecruiters.com/<company_identifier>`, `careers.smartrecruiters.com/<company_identifier>`), Workday (`https://<tenant>.<wd_instance>.myworkdayjobs.com/(?:[a-z-]+/)?<site>`), Apple (`jobs.apple.com`), and Amazon (`amazon.jobs`), returning `422 Unprocessable Entity` with a clear message on unsupported or malformed URLs.
- **OpenAPI Contract & Multi-Client Type Sync:** Export updated `docs/openapi.json` and regenerate both `web/src/api/generated.ts` and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/` so all CI drift checks remain green.
- **Upgraded Company ATS Portals Management UI (`web/`):**
  - Upgrade the `Company ATS Sources` section on `/expeditions` (`web/src/features/companies/` components wired into `ExpeditionsPage.tsx`, preserving the 5-tab mobile/desktop navigation rail) to show each portal's `name`, monospace `id`, `connector_type` badge, `broad_portal` badge, `last_checked_at` timestamp, health pill (`OK` / `Error` with error tooltip and visible summary / `Unchecked`), enabled switch (`PATCH /api/v1/companies/{id}`), single-company `Check` button (`POST /api/v1/companies/check` with `company_ids: [id]`), `Edit` button, and `Delete` button, plus an `Add Company` trigger.
  - Shared `Add Company` / `Edit Company` modal (`CompanyFormModal`) featuring a Quick Paste Career URL bar + `Auto-Fill` button (`POST /api/v1/companies/parse-url`), a Guided Connector Form with dynamic typed inputs for all 7 connector types plus an optional `Advanced JSON` toggle preserving extra config keys, auto-derived `id` slug on create (locked on edit, validated against `^[a-z0-9][a-z0-9_-]*$`), `name`, `broad_portal` toggle, `enabled` toggle, and an inline `Test Connection` button (`POST /api/v1/companies/test`) showing green/red pre-save results (`sample_count`, `note`, or `error`).
  - `DeleteCompanyDialog` clearly warning that deleting a company also cascades and deletes its ingested jobs (`DELETE /api/v1/companies/{id}`).
- **Offline Verification & CI Coverage:** Offline pytest unit/integration tests covering all 7 ATS URL formats, invalid URL rejections, mocked `POST /api/v1/companies/test`, and cascade delete; offline Vitest component tests and updated Playwright E2E smoke fixtures covering URL auto-fill, connector-specific fields, pre-save connection tests, edit, toggle, and delete confirmation, verified via `make check`, `make web-check`, and `make apple-check`.

**Out of Scope:**
- Adding new ATS connector types beyond the 7 registered public connectors (`apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`).
- Fetching external career pages or HTML scraping to resolve custom corporate domains into ATS URLs (parsing is strictly offline and deterministic; zero bot-gate or CAPTCHA bypassing).
- Database schema changes or Alembic migrations (`companies` and `ON DELETE CASCADE` on `jobs` are already in place).
- Adding a sixth top-level navigation item (the upgraded management view lives cleanly inside `/expeditions`) or building native SwiftUI company-management views (only Swift OpenAPI generated DTOs are synced).
- Modifying Stage-2 filtering, Stage-3 Flare scoring, or Resume Tailoring behavior.

## Capabilities

### New Capabilities
<!-- None: extends existing expedition-api and scout-hq-web-app capabilities. -->

### Modified Capabilities
- `expedition-api`: Add stateless pre-save connection testing (`POST /api/v1/companies/test`), deterministic career URL auto-fill parsing (`POST /api/v1/companies/parse-url`), cascade delete spec coverage (`DELETE /api/v1/companies/{id}`), and OpenAPI contract synchronization.
- `scout-hq-web-app`: Upgrade `Company ATS Sources` on `/expeditions` with full portal management list (badges, timestamps, health pills, single check, enable toggle, edit, delete), shared guided Add/Edit modal with URL Auto-Fill and pre-save connection test, cascade-warning Delete confirmation dialog, and offline Vitest/Playwright verification.

## Impact

- **Backend API & Services:** `backend/src/outwall/schemas.py`, `backend/src/outwall/api/routes_companies.py`, `backend/src/outwall/services/company_url_parser.py`.
- **OpenAPI & Generated Clients:** `docs/openapi.json`, `web/src/api/generated.ts`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPITypes.swift`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPIOperations.swift`.
- **Frontend (`web/`):** `web/src/api/types.ts`, `web/src/api/client.ts`, `web/src/api/queries.ts`, `web/src/features/companies/` (`connectorSchemas.ts`, `CompanySourcesSection.tsx`, `CompanyFormModal.tsx`, `DeleteCompanyDialog.tsx`), `web/src/features/expeditions/ExpeditionsPage.tsx`.
- **Offline Tests:** `backend/tests/test_company_url_parser.py`, `backend/tests/test_api_integration.py`, `web/src/features/companies/CompanyManagement.test.tsx`, `web/src/features/expeditions/ExpeditionsPage.test.tsx`, `web/src/test/fixtures.ts`, `web/e2e/smoke.spec.ts`.
