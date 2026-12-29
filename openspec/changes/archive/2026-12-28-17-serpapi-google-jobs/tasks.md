# Tasks

## 1. Settings, secret validation, and documentation

- [x] 1.1 Add `serpapi_api_key: str | None = None` to `Settings` in `backend/src/outwall/config.py` (reading `OUTWALL_SERPAPI_API_KEY` exclusively from `.env` or environment variables).
- [x] 1.2 Reject any case-insensitive `api_key` key inside `connector_config_json` for `serpapi_google_jobs` with HTTP `422` in `backend/src/outwall/schemas.py` (`CompanyCreate`, `CompanyUpdate`, and `CompanyTestRequest`) and in `backend/src/outwall/api/routes_companies.py` (`update_company`) against the resolved `connector_type` (`payload.connector_type or company.connector_type`) so `PATCH` cannot insert `api_key` when `connector_type` is omitted.
- [x] 1.3 Document `OUTWALL_SERPAPI_API_KEY`, SerpApi's 250 searches/month free-tier quota math (`6 × 1/day × 30 = 180`), and how to enable the 6 disabled seed entries in `.env.example` and `README.md`.

## 2. Relative posted-date parsing

- [x] 2.1 Extend `parse_posted_at` in `backend/src/outwall/connectors/dates.py` to parse Google Jobs relative phrases without a leading `"Posted "` prefix (`"Today"`, `"Yesterday"`, `"45 minutes ago"`, `"12 hours ago"`, `"1 day ago"`, `"3 days ago"`, `"2 weeks ago"`, `"1 month ago"`, `"30+ days ago"`) while preserving existing Workday and absolute date formats; add unit tests in `backend/tests/test_posted_dates.py` and verify with `backend/.venv/bin/pytest backend/tests/test_posted_dates.py`.

## 3. SerpApi Google Jobs connector and offline fixtures

- [x] 3.1 Add offline fixtures under `backend/tests/fixtures/connectors/`: `serpapi_google_jobs_page1.json` (covering `jobs_results[]` with and without `detected_extensions.salary`, `work_from_home: true`, `posted_at`, `apply_options`, `share_link`, unrelated employer rows such as `"Lambda"` and `"Metal Works"`, and `serpapi_pagination.next_page_token`), `serpapi_google_jobs_page2.json` (including an overlapping `job_id` for deduplication and no next token), and `serpapi_google_jobs_empty.json` (`"Google hasn't returned any results for this query."`).
- [x] 3.2 Implement `backend/src/outwall/connectors/serpapi_google_jobs.py` routed through `PoliteHttpClient.get_json(..., retry_429=False)` with: constructor DI `api_key: str | None = None` defaulting to `get_settings().serpapi_api_key`, fail-fast missing-key `ConnectorError` (`0` outbound requests), rejection of `api_key` in `self.config`, `_redact_api_key` stripping exact secrets and `api_key=...` query substrings across all error paths, `max_pages` default `1` (clamped `1..10`) with `next_page_token` loop guard, word-boundary comma-separated/list `company_match` filtering, empty-result handling, and `detail_fetched = True` (`fetch_detail` no-op); register `"serpapi_google_jobs"` in `backend/src/outwall/connectors/__init__.py`.
- [x] 3.3 Update `supported_connector_types()` assertions in `backend/tests/test_connectors.py` to all 14 sorted types and add offline unit tests covering single-page normalization, unlisted salary preservation, `fetch_detail` no-op (`0` HTTP calls), `company_match` word-boundary/alias filtering, pagination + `max_pages` cap + repeated-token loop guard, empty-result handling, SerpApi JSON `"error"` responses, missing API key fail-fast (`0` outbound requests), `api_key` in config rejection, and API key redaction on HTTP errors, network exceptions, JSON errors, and `check()`; verify with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k "registry or serpapi"`.

## 4. Expedition per-company refresh cooldown and API integration tests

- [x] 4.1 Extend `backend/src/outwall/services/expedition.py` to honor optional `min_refresh_hours` in `connector_config_json` by inspecting recent completed `Expedition` rows (normalizing naive SQLite UTC datetimes to UTC) where `company.id` is in `company_ids_json`, not in `stats_json["errors"]`, and not in `stats_json["skipped_cooldown"]`; skip companies within cooldown with `0` outbound requests, record them under `stats_json["skipped_cooldown"]`, and leave `companies.last_error` and `stats_json["errors"]` clean.
- [x] 4.2 Add offline integration tests in `backend/tests/test_api_integration.py` covering `min_refresh_hours` skip within cooldown, run after cooldown expiry, immediate retry after prior error, no cooldown consumption from `POST /api/v1/companies/check` or `/test`, missing-key isolation across companies in an expedition, and HTTP `422` rejection of `api_key` on `POST /api/v1/companies`, `POST /api/v1/companies/test`, and `PATCH /api/v1/companies/{id}` (with and without `connector_type`); verify with `backend/.venv/bin/pytest backend/tests/test_api_integration.py -k "serpapi or cooldown or company"`.

## 5. Default seed catalog expansion

- [x] 5.1 Add `amd`, `meta`, `github`, `keysight`, `molex`, and `siemens` on `serpapi_google_jobs` to `backend/seed/defaults.json` with `enabled: false`, `broad_portal: true`, `max_pages: 1`, `min_refresh_hours: 24`, `location: "United States"`, `gl: "us"`, `hl: "en"`, `chips: "date_posted:week"`, explicit `query` and `company_match`, and NO `api_key` field.
- [x] 5.2 Update seed count assertions (`56 -> 62`, additive `57 -> 63`) and add per-entry assertions (verifying `enabled is False`, `connector_type == "serpapi_google_jobs"`, `max_pages == 1`, `min_refresh_hours == 24`, and `"api_key"` absent from `connector_config_json`) in `backend/tests/test_schema_and_seed.py` and `backend/tests/test_api_integration.py`; verify with `backend/.venv/bin/pytest backend/tests/test_schema_and_seed.py backend/tests/test_api_integration.py -k "seed or health or companies"`.

## 6. Web guided company modal parity

- [x] 6.1 Extend `web/src/features/companies/connectorSchemas.ts` with `serpapi_google_jobs` type, label, defaults (`max_pages: 1`, `min_refresh_hours: 24`, `gl: "us"`, `hl: "en"`, `chips: "date_posted:week"`, `location: "United States"`), required `query` validation, and `api_key` rejection; verify with `make web-typecheck`.
- [x] 6.2 Add guided fields (`query`, `company_match`, `location`, `gl`, `hl`, `chips`, `max_pages`, `min_refresh_hours`, `.env` `OUTWALL_SERPAPI_API_KEY` helper note, NO `api_key` input, default `broad_portal: true` in create mode) in `web/src/features/companies/CompanyFormModal.tsx`, extend `web/src/features/companies/CompanyManagement.test.tsx` to cover the new connector option, validation rules, `api_key` rejection via `Advanced JSON`, and absence of any secret input, and verify with `make web-test`.

## 7. Apple client parity

- [x] 7.1 Add `"serpapi_google_jobs"` to `connectorTypes` in `apple/Packages/OutwallKit/Sources/OutwallUI/Views/ExpeditionsView.swift` and verify with `make apple-check` (confirming no generated client drift).

## 8. Integration verification

- [x] 8.1 Run `make check` (ruff lint, offline pytest, migrate-check, OpenAPI drift), `make web-check` (types, lint, typecheck, Vitest, build, Playwright), and `make apple-check`, confirming all new fixtures and tests execute automatically under existing `Makefile` targets and `.github/workflows/ci.yml` jobs with zero live network calls, no Alembic migration, and no OpenAPI/client drift.

## Workflow follow-up

- Work on branch `feat/17-serpapi-google-jobs` based on latest `origin/main` for planning and implementation commits, using Conventional Commits (`<= 72` chars, no AI attribution), and merge through a Pull Request using rebase and merge with `.github/pull_request_template.md`.
- Archive the change after implementation, review, and `openspec validate "17-serpapi-google-jobs" --strict` pass.
- Verify the archived result.
