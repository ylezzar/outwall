# Tasks

## 1. Workday compatibility and diagnostics

- [x] 1.1 Add optional `status_code` to `ConnectorError`, set it in `PoliteHttpClient.request_json()` on HTTP failure responses (4xx, 429, 5xx), extend the shared Workday pacing/circuit bucket to `*.myworkdaysite.com`, and verify existing HTTP client tests pass with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k http_client`.
- [x] 1.2 Update `backend/src/outwall/services/company_url_parser.py` so hyphenated `myworkdayjobs.com` host labels map to underscore tenant IDs, `wdN.myworkdaysite.com/[locale/]recruiting/<tenant>/<site>` URLs parse into `workday` config with `host`, and the supported-format guidance text lists both Workday shapes; add parser tests in `backend/tests/test_company_url_parser.py` and verify with `backend/.venv/bin/pytest backend/tests/test_company_url_parser.py`.
- [x] 1.3 Update `backend/src/outwall/connectors/workday.py` to derive a hyphenated host label from underscore tenants, honor optional `host` for CXS URLs and `/recruiting/<tenant>/<site>` public URLs/Referer, and translate HTTP 422/404 responses into actionable `tenant`/`wd_instance`/`site` error messages for `check`, `list_jobs`, and `fetch_detail`; add mocked tests for underscore-tenant host derivation, `myworkdaysite.com` URLs/headers, and the 422 error message, verified with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k workday`.

## 2. Oracle Recruiting Cloud connector

- [x] 2.1 Add offline fixtures `backend/tests/fixtures/connectors/oracle_recruiting_list.json` (two requisition pages with primary/secondary locations, workplace type, and posted date) and `oracle_recruiting_detail.json` (description, qualifications, responsibilities HTML, extra locations), implement `backend/src/outwall/connectors/oracle_recruiting.py` with `check`, offset-paginated `list_jobs`, `fetch_detail`, and actionable host/site error messages, register `oracle_recruiting` in the connector registry, and add mocked list/detail/pagination/error tests; update the registry test to 8 sorted types and verify with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k "registry or oracle_recruiting"`.

## 3. Eightfold connector

- [x] 3.1 Add offline fixtures `backend/tests/fixtures/connectors/eightfold_search.json` (two 10-position pages with total count above 10) and `eightfold_detail.json`, implement `backend/src/outwall/connectors/eightfold.py` with fixed 10-position `start` pagination, detail enrichment that preserves list fields, and HTTP 403 PCSX-disabled diagnostics, and register `eightfold` in the connector registry and exports.
- [x] 3.2 Update the registry test to all 9 sorted connector types (replace the old `"eightfold"` unknown-type example with a truly unknown type), add mocked tests for Eightfold list normalization/pagination, detail preservation, and 403 check/list errors, and verify with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k "registry or eightfold"`.

## 4. URL auto-fill and API validation

- [x] 4.1 Extend `backend/src/outwall/services/company_url_parser.py` to parse Oracle Recruiting Cloud `*.oraclecloud.com` URLs containing `/sites/<site_number>` into `oracle_recruiting` drafts and reject Oracle URLs without a site segment with actionable guidance; add parser tests in `backend/tests/test_company_url_parser.py` and verify with `backend/.venv/bin/pytest backend/tests/test_company_url_parser.py`.
- [x] 4.2 Add or extend offline API tests in `backend/tests/test_api_integration.py` confirming `POST /api/v1/companies/test` and `POST /api/v1/companies` accept `oracle_recruiting` and `eightfold` configs, `POST /api/v1/companies/parse-url` parses an Oracle URL, and unknown connector types return 422 listing all 9 supported types; verify with `backend/.venv/bin/pytest backend/tests/test_api_integration.py -k "company or parse"`.

## 5. Seed catalog refresh

- [x] 5.1 Confirm public portal configs for target companies (Ditto, Sunday Robotics, Alarm.com, Telesat, Snap, Palo Alto Networks, Akamai, Nokia, Fortinet, Infoblox, Microsoft, Qualcomm) and add only verified entries to `backend/seed/defaults.json` with their correct connector types and configs; update `backend/tests/test_schema_and_seed.py` expected company count and connector-type set, and verify with `backend/.venv/bin/pytest backend/tests/test_schema_and_seed.py`.

- [x] 5.2 Update startup company seeding to insert only missing default company IDs without modifying existing rows, and verify with `backend/.venv/bin/pytest backend/tests/test_schema_and_seed.py`.

## 6. Web company form

- [x] 6.1 Extend `web/src/features/companies/connectorSchemas.ts` with `oracle_recruiting` and `eightfold` connector types, options, defaults, validation (`host` + `site_number`; `host` + `domain`), and optional Workday `host`; verify with `make web-typecheck`.
- [x] 6.2 Add guided fields in `web/src/features/companies/CompanyFormModal.tsx` for `oracle_recruiting`, `eightfold`, and optional Workday `host`, update `web/src/features/companies/CompanyManagement.test.tsx` for the new options, validation, and auto-fill, and verify with `make web-test`.

## 7. Apple client parity

- [x] 7.1 Add `oracle_recruiting` and `eightfold` to the `connectorTypes` picker in `apple/Packages/OutwallKit/Sources/OutwallUI/Views/ExpeditionsView.swift` and verify with `make apple-check` (no generated client drift).

## 8. Integration verification

- [x] 8.1 Run `make check` (ruff lint, offline pytest, migrate-check, OpenAPI drift) and `make web-check` (types, lint, typecheck, Vitest, build, Playwright), and confirm all new test files and cases run under the existing `Makefile` targets and `.github/workflows/ci.yml` jobs with zero live network calls and no schema migration.

## Workflow follow-up

- Work on branch `feat/14-platform-family-connectors` for planning and implementation commits, and merge through a Pull Request with rebase and merge.
- Archive the change after implementation, review, and `openspec validate --strict` pass.
