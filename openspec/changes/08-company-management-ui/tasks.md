# Tasks

## 1. Backend Schemas & Deterministic Career URL Parser

- [x] 1.1 Add `CompanyTestRequest`, `CompanyTestResponse`, `CompanyUrlParseRequest`, and `CompanyUrlParseResponse` to `backend/src/outwall/schemas.py` (with `CONNECTOR_REGISTRY` validation on `CompanyTestRequest` and `^[a-z0-9][a-z0-9_-]*$` pattern on `CompanyUrlParseResponse.id`), and verify schema imports and existing backend tests pass.
- [x] 1.2 Implement `backend/src/outwall/services/company_url_parser.py` deterministically parsing all 7 supported ATS URL formats offline (`greenhouse`, `lever`, `ashby`, `smartrecruiters`, `workday` with strict BCP-47 locale disambiguation, `apple`, `amazon`) with derived `id`/`name` and clear `ValueError` messages on invalid/unsupported URLs, and verify with offline unit tests in `backend/tests/test_company_url_parser.py`.

## 2. Backend Endpoints & Multi-Client OpenAPI Sync

- [x] 2.1 Register `POST /api/v1/companies/test` (stateless `connector.check(bypass_circuit=True)` without DB reads/writes) and `POST /api/v1/companies/parse-url` (converting `ValueError` to `422 Unprocessable Entity`) in `backend/src/outwall/api/routes_companies.py` before `/{company_id}` routes, and verify with offline mocked FastAPI `TestClient` tests in `backend/tests/test_api_integration.py` covering `/parse-url` (`200` and `422`), mocked `/test` (valid, failing/missing config, `422` unsupported connector, zero DB writes), and `DELETE /api/v1/companies/{id}` job cascade.
- [x] 2.2 Run `make openapi`, `make web-types`, and `make apple-types` to synchronize `docs/openapi.json`, `web/src/api/generated.ts`, and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/`, and confirm `make openapi-check`, `make web-types-check`, and `make apple-types-check` pass with zero drift.

## 3. Frontend Typed API Client & React Query Hooks

- [x] 3.1 Re-export `CompanyTestRequest`, `CompanyTestResponse`, `CompanyUrlParseRequest`, and `CompanyUrlParseResponse` in `web/src/api/types.ts`, add `deleteCompany`, `testCompany`, and `parseCompanyUrl` to `web/src/api/client.ts`, and add `useCreateCompany`, `useDeleteCompany`, `useTestCompany`, and `useParseCompanyUrl` to `web/src/api/queries.ts`; verify `make web-typecheck` passes.

## 4. Frontend Company Management UI (`web/src/features/companies/` & `/expeditions`)

- [x] 4.1 Create `web/src/features/companies/connectorSchemas.ts` defining typed config builders/defaults for all 7 connectors (`greenhouse`, `lever`, `ashby`, `smartrecruiters`, `workday`, `apple`, `amazon`), `slugifyCompanyId()`, `COMPANY_ID_PATTERN` validation, Apple comma/tag `queries` parsing, Workday `wd_instance` presets (`wd1`, `wd3`, `wd5`, `wd503`) with custom fallback, and lossless merge preserving extra `connector_config_json` keys; verify via unit tests in `web/src/features/companies/CompanyManagement.test.tsx`.
- [x] 4.2 Create `web/src/features/companies/CompanyFormModal.tsx` (shared accessible `role="dialog"` Add/Edit modal with Quick Paste URL + `Auto-Fill`, Guided Connector Form + `Advanced JSON` toggle, auto-derived/locked ID slug, `broad_portal` & `enabled` toggles, inline `Test Connection` green/red feedback, and inline `409`/`422` errors) and `web/src/features/companies/DeleteCompanyDialog.tsx` (cascade-warning confirmation dialog invoking `DELETE /api/v1/companies/{id}`), and verify all modal/dialog interactions via mocked Vitest tests in `web/src/features/companies/CompanyManagement.test.tsx`.
- [x] 4.3 Create `web/src/features/companies/CompanySourcesSection.tsx` displaying portal `name`, `id`, `connector_type` badge, `broad_portal` badge, `last_checked_at` timestamp, health pill (`OK` / `Error` with tooltip / `Unchecked`), enabled switch, single-company `Check`, `Edit`, `Delete`, and `Add Company`, and integrate it into `web/src/features/expeditions/ExpeditionsPage.tsx` (pruning deleted IDs from `selectedCompanyIds`); verify both `ExpeditionsPage.test.tsx` and `CompanyManagement.test.tsx` pass offline.

## 5. Offline Playwright E2E Coverage & Full CI Parity Verification

- [x] 5.1 Update `web/src/test/fixtures.ts` and `web/e2e/smoke.spec.ts` with offline mocked routes (`POST /api/v1/companies`, `POST /api/v1/companies/parse-url`, `POST /api/v1/companies/test`, `DELETE /api/v1/companies/{id}`) and E2E assertions covering URL auto-fill, pre-save connection test, add/edit, enable toggle, and delete confirmation.
- [x] 5.2 Confirm all new backend and frontend tests are automatically executed by `.github/workflows/ci.yml` and `Makefile`, and run `make check`, `make web-check`, and `make apple-check` locally with zero live network calls.
