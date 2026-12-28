# Tasks

## 1. Shared HTTP client non-JSON and streaming support

- [x] 1.1 Refactor `backend/src/outwall/connectors/http_client.py` to add `get_text` and context-managed `stream_bytes` sharing per-host pacing, stateless cookie isolation, Cloudflare challenge fail-fast, `Retry-After` handling, and `ConnectorError(status_code=...)` with `request_json`; add mocked HTTP client tests in `backend/tests/test_connectors.py` covering cookie isolation, challenge fail-fast on `get_text`, early stream close, and non-2xx errors, verified with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k http_client`.

## 2. Eightfold legacy `apply_v2` mode

- [x] 2.1 Add offline fixtures `backend/tests/fixtures/connectors/eightfold_apply_v2_list.json` and `backend/tests/fixtures/connectors/eightfold_apply_v2_detail.json`, extend `backend/src/outwall/connectors/eightfold.py` with optional `api_mode` (`"pcsx"` default, `"apply_v2"` for legacy `/api/apply/v2/jobs` and `/api/apply/v2/jobs/{id}`), keep PCSX HTTP 403 diagnostics intact without silent fallback, and reject unrecognized `api_mode` values cleanly; add mocked tests in `backend/tests/test_connectors.py` and verify with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k eightfold`.

## 3. Rippling ATS connector

- [x] 3.1 Add offline fixtures `backend/tests/fixtures/connectors/rippling_list.json` (two v2 pages with duplicate multi-location job IDs) and `backend/tests/fixtures/connectors/rippling_detail.json` (`description.company`/`role`, `createdOn`, `workLocations`, `payRangeDetails`), implement `backend/src/outwall/connectors/rippling.py`, register `rippling` in `backend/src/outwall/connectors/__init__.py`, and add mocked list/dedupe/detail/error tests in `backend/tests/test_connectors.py`; verify with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k "registry or rippling"`.

## 4. Comeet Careers API connector

- [x] 4.1 Add offline fixture `backend/tests/fixtures/connectors/comeet_positions.json` (positions with `details[]`, `location` + `is_remote`, `workplace_type`, `time_updated`, `url_active_page`), implement `backend/src/outwall/connectors/comeet.py` with single-request `details=true` normalization (`detail_fetched = True`) and token-masked 400/401/403/404 diagnostics, register `comeet` in `backend/src/outwall/connectors/__init__.py`, and add mocked tests in `backend/tests/test_connectors.py`; verify with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k "registry or comeet"`.

## 5. UKG Pro Recruiting connector

- [x] 5.1 Add offline fixtures `backend/tests/fixtures/connectors/ukg_pro_list.json` (two `LoadSearchResults` pages with `BriefDescription`, `Locations`, `PostedDate`, `JobLocationType`) and `backend/tests/fixtures/connectors/ukg_pro_detail.html` (minimal HTML wrapping `CandidateOpportunityDetail({...})`), implement `backend/src/outwall/connectors/ukg_pro.py` using `POST LoadSearchResults` and `json.JSONDecoder().raw_decode()` via `PoliteHttpClient.get_text` with `BriefDescription` fallback, register `ukg_pro` in `backend/src/outwall/connectors/__init__.py`, and add mocked tests in `backend/tests/test_connectors.py`; verify with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k "registry or ukg_pro"`.

## 6. Google Careers XML feed connector

- [x] 6.1 Add offline fixture `backend/tests/fixtures/connectors/google_careers_feed.xml` (valid `<jobs>` feed covering multiple employers, categories, locations, salary text, and remote/hybrid/onsite flags), implement `backend/src/outwall/connectors/google_careers.py` using `stream_bytes` and `xml.etree.ElementTree.iterparse` with element clearing, `query`/`employer`/`max_jobs` filtering, bounded `check`, and malformed-XML handling, register `google_careers` in `backend/src/outwall/connectors/__init__.py`, update `supported_connector_types()` registry assertions in `backend/tests/test_connectors.py` to all 13 sorted types, and add mocked tests (including malformed XML and early stream close); verify with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k "registry or google_careers"`.

## 7. URL auto-fill parser and API validation

- [x] 7.1 Extend `backend/src/outwall/services/company_url_parser.py` with deterministic offline parsing for Rippling (`ats.rippling.com/<slug>`), UKG Pro (`*.ultipro.{com,ca}/<tenant>/JobBoard/<board_id>`), and Google Careers (`careers.google.com`, `google.com/about/careers/...`), plus updated supported-format guidance on 422 errors; add parser tests in `backend/tests/test_company_url_parser.py` and verify with `backend/.venv/bin/pytest backend/tests/test_company_url_parser.py`.
- [x] 7.2 Extend `backend/tests/test_api_integration.py` to confirm `POST /api/v1/companies/parse-url` parses Rippling, UKG Pro, and Google Careers URLs, `POST /api/v1/companies/test` and `POST /api/v1/companies` accept all 4 new connectors and Eightfold `api_mode`, and unknown connector types return 422 listing all 13 supported types; verify with `backend/.venv/bin/pytest backend/tests/test_api_integration.py -k "company or parse"`.

## 8. Default seed catalog expansion

- [x] 8.1 Add verified entries for `uber` (`oracle_recruiting`), `netapp` (`eightfold` with `api_mode: "apply_v2"`), `todyl` (`rippling`), `drivenets` (`comeet`), `applogicnetworks` (`ukg_pro`), and `google` (`google_careers`) to `backend/seed/defaults.json` and remove `palantir` from defaults (totaling 56 companies; omit AMD, GitHub, Keysight, Meta, Molex, and Siemens), update `backend/tests/test_schema_and_seed.py` (counts 51 -> 56, additive test 52 -> 57, per-entry config and connector-type assertions) and `backend/tests/test_api_integration.py` (count 51 -> 56 and new ID assertions), and verify with `backend/.venv/bin/pytest backend/tests/test_schema_and_seed.py backend/tests/test_api_integration.py -k "seed or health or companies"`.

## 9. Web guided company modal parity

- [x] 9.1 Extend `web/src/features/companies/connectorSchemas.ts` with `rippling`, `comeet`, `ukg_pro`, and `google_careers` types, options, defaults, and required-field validation, plus optional `api_mode` on `eightfold`; verify with `make web-typecheck`.
- [x] 9.2 Add guided fields in `web/src/features/companies/CompanyFormModal.tsx` for the 4 new connector types and Eightfold `api_mode` selector (`pcsx` / `apply_v2`), extend `web/src/features/companies/CompanyManagement.test.tsx` for all new options, validation rules, and auto-fill flows, and verify with `make web-test`.

## 10. Apple client parity

- [x] 10.1 Add `rippling`, `comeet`, `ukg_pro`, and `google_careers` to `connectorTypes` in `apple/Packages/OutwallKit/Sources/OutwallUI/Views/ExpeditionsView.swift` and verify with `make apple-check` (confirming no generated client drift).

## 11. Integration verification

- [x] 11.1 Run `make check` (ruff lint, offline pytest, migrate-check, OpenAPI drift) and `make web-check` (types, lint, typecheck, Vitest, build, Playwright), confirming all new fixtures and tests run automatically under existing `Makefile` targets and `.github/workflows/ci.yml` jobs with zero live network calls and no schema migration.

## Workflow follow-up

- Work on branch `feat/16-extended-ats-connectors` for planning and implementation commits, and merge through a Pull Request using rebase and merge.
- Archive the change after implementation, review, and `openspec validate "16-extended-ats-connectors" --strict` pass.
- Verify the archived result.
