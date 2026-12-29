# Spec Delta

## Purpose

Extend the Scout HQ guided Add and Edit Company modal to support all 14 public ATS connector types including `serpapi_google_jobs` with `.env`-only secret guidance and quota-safe defaults.

## MODIFIED Requirements

### Requirement: Guided Add and Edit Company Modal with URL Auto-Fill and Pre-Save Connection Test
Clicking `Add Company` or `Edit` SHALL open an accessible modal (`role="dialog"`) with a Quick Paste Career URL `Auto-Fill` bar, a dynamic Guided Connector Form for all 14 connector types plus an optional `Advanced JSON` toggle, `id`/`name`/`broad_portal`/`enabled` controls, and an inline `Test Connection` action.

#### Scenario: Quick Paste Career URL auto-fills form fields and surfaces 422 errors inline
- **WHEN** the user pastes a career URL and clicks `Auto-Fill`
- **THEN** the client MUST call `POST /api/v1/companies/parse-url` with `{ url }`, populate `name`, `id` (in create mode), `connector_type`, `broad_portal`, and the typed connector fields on `200 OK`, or show the backend error inline on `422` without clearing existing draft inputs

#### Scenario: Guided Connector Form adapts fields per connector type and syncs with Advanced JSON
- **WHEN** the user selects `greenhouse`, `lever`, `ashby`, `smartrecruiters`, `workday`, `apple`, `amazon`, `oracle_recruiting`, `eightfold`, `rippling`, `comeet`, `ukg_pro`, `google_careers`, or `serpapi_google_jobs` in the modal
- **THEN** the form MUST render typed inputs for that connector's parameters:
  - `greenhouse`: `board_token`
  - `lever`: `site`
  - `ashby`: `job_board_name`
  - `smartrecruiters`: `company_identifier`
  - `workday`: `tenant`, `wd_instance`, `site`, optional `host`, `search_text`, `limit`, `max_pages`
  - `apple`: `locale`, `queries`, `max_pages`
  - `amazon`: `query`, `max_pages`, `result_limit`
  - `oracle_recruiting`: `host`, `site_number`, `search_text`, `limit`, `max_pages`
  - `eightfold`: `host`, `domain`, optional `api_mode` (`pcsx` / `apply_v2`), `search_text`, `location`, `max_pages`
  - `rippling`: `slug`
  - `comeet`: `company_uid`, `token`
  - `ukg_pro`: `host`, `tenant`, `board_id`, `search_text`, `limit`, `max_pages`
  - `google_careers`: `query`, `employer`, `max_jobs`, optional `feed_url`
  - `serpapi_google_jobs`: `query` (required), `company_match`, `location`, `gl`, `hl`, `chips`, `max_pages` (default `1`), `min_refresh_hours` (default `24`), with a helper note pointing to `OUTWALL_SERPAPI_API_KEY` in `.env` and NO `api_key` input field
  and toggling `Advanced JSON` MUST preserve extra JSON keys and block submission on invalid JSON syntax

#### Scenario: Guided form validation requires platform identifiers before submit
- **WHEN** the user tries to save an `oracle_recruiting` company without `host` or `site_number`, an `eightfold` company without `host` or `domain`, a `rippling` company without `slug`, a `comeet` company without `company_uid` or `token`, a `ukg_pro` company without `host`, `tenant`, or `board_id`, or a `serpapi_google_jobs` company without `query` (or with an `api_key` key added in `Advanced JSON`)
- **THEN** the client MUST block submission with an inline validation message naming the missing field or directing the user to set `OUTWALL_SERPAPI_API_KEY` in `.env`, while `workday` still requires `tenant` and `site` with optional `host`, `eightfold` treats `api_mode` as optional (defaulting to `pcsx`), `google_careers` allows optional `query`, `employer`, and `feed_url`, and `serpapi_google_jobs` defaults `broad_portal` to `true` in create mode

#### Scenario: Pre-save Test Connection reports inline green or red result without saving
- **WHEN** the user clicks `Test Connection` inside the Add/Edit modal
- **THEN** the client MUST call `POST /api/v1/companies/test` with `{ connector_type, connector_config_json }` and render an inline green banner (`sample_count` and `note`) when `ok == true` or an inline red banner (`error`) when `ok == false` without calling `POST` or `PATCH /api/v1/companies`

#### Scenario: Create validates ID slug and Edit locks ID while persisting changes
- **WHEN** the user enters `name` in Add mode, edits fields, and submits, vs. opening Edit mode on an existing company
- **THEN** Add mode MUST auto-derive and validate `id` against `^[a-z0-9][a-z0-9_-]*$` and call `POST /api/v1/companies` (surfacing `409`/`422` errors inline), while Edit mode MUST keep `id` locked/disabled and submit changes via `PATCH /api/v1/companies/{id}`
