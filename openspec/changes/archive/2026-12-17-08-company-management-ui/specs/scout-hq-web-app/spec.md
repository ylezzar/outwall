# Spec Delta

## MODIFIED Requirements

### Requirement: Expeditions Control Center, Funnel Telemetry, and Company Health Checks
The Expeditions view SHALL allow launching expeditions across all enabled companies or a selected subset, triggering non-blocking `"Score All Pending"` backlog drains alongside live scoring queue progress and pause/resume controls, inspecting funnel telemetry and historical runs, and managing tracked Company ATS Sources (add, edit, test, check, toggle, and delete).

#### Scenario: Launching an expedition runs ingestion and renders funnel telemetry
- **WHEN** the user selects all enabled companies or specific companies, sets `max_batch`, and clicks `Launch Expedition`
- **THEN** the client MUST disable duplicate submission while calling `POST /api/v1/expeditions`, and upon completion render the funnel telemetry card (`Fetched → Unseen → Territory → Pre-Filtered → Flares`) including `salary_rejected`, `queued_for_scoring`, and per-company errors

#### Scenario: Scoring pending flares updates expedition scoring summary
- **WHEN** an expedition has `ready_for_flare > 0` or `pending_flare` jobs exist and the user triggers `Score Pending Flares` or `Score All Pending`
- **THEN** the client MUST call `POST /api/v1/expeditions/{id}/score` or `POST /api/v1/scoring/score-all` (`202 Accepted`) and display either the expedition scoring summary or the live background scoring queue progress bar

#### Scenario: Company source health checks and enable toggles update source status
- **WHEN** the user clicks `Check Sources` (or checks a single company) or toggles a company's enabled switch
- **THEN** the client MUST call `POST /api/v1/companies/check` (rendering `ok`, `sample_count`, `note`, and `error` per company) or `PATCH /api/v1/companies/{id}` and refresh the company list

## ADDED Requirements

### Requirement: Company ATS Portals Management List
The `Company ATS Sources` section on `/expeditions` SHALL render every tracked portal with its `name`, `id`, `connector_type` badge, `broad_portal` indicator badge, `last_checked_at` timestamp, health status pill (`OK` / `Error` with error tooltip / `Unchecked`), enabled switch, single-company `Check` button, `Edit` button, `Delete` button, and an `Add Company` button.

#### Scenario: Portal rows display metadata badges, last-checked timestamp, and health pill states
- **WHEN** the company list includes a checked healthy portal, a checked failing portal with `last_error`, an unchecked portal (`last_checked_at: null`, `last_error: null`), and a `broad_portal: true` portal
- **THEN** the UI MUST display `id`, `connector_type`, a `Broad Portal` badge where `broad_portal == true`, formatted `last_checked_at` (or `"Never checked"`), and distinct `OK`, `Error` (with accessible error tooltip and message), and `Unchecked` health pills

#### Scenario: Single-company Check probes only the selected company
- **WHEN** the user clicks `Check` on a single company row
- **THEN** the client MUST call `POST /api/v1/companies/check` with `{ company_ids: [id] }` and update that row's health status (`sample_count`, `note`, or `error`) without checking other companies

### Requirement: Guided Add and Edit Company Modal with URL Auto-Fill and Pre-Save Connection Test
Clicking `Add Company` or `Edit` SHALL open an accessible modal (`role="dialog"`) with a Quick Paste Career URL `Auto-Fill` bar, a dynamic Guided Connector Form for all 7 connector types plus an optional `Advanced JSON` toggle, `id`/`name`/`broad_portal`/`enabled` controls, and an inline `Test Connection` action.

#### Scenario: Quick Paste Career URL auto-fills form fields and surfaces 422 errors inline
- **WHEN** the user pastes a career URL and clicks `Auto-Fill`
- **THEN** the client MUST call `POST /api/v1/companies/parse-url` with `{ url }`, populate `name`, `id` (in create mode), `connector_type`, `broad_portal`, and the typed connector fields on `200 OK`, or show the backend error inline on `422` without clearing existing draft inputs

#### Scenario: Guided Connector Form adapts fields per connector type and syncs with Advanced JSON
- **WHEN** the user selects `greenhouse`, `lever`, `ashby`, `smartrecruiters`, `workday`, `apple`, or `amazon` in the modal
- **THEN** the form MUST render typed inputs for that connector's parameters (`board_token`; `site`; `job_board_name`; `company_identifier`; `tenant`, `wd_instance`, `site`, `search_text`, `limit`, `max_pages`; `locale`, `queries`, `max_pages`; `query`, `max_pages`, `result_limit`), and toggling `Advanced JSON` MUST preserve extra JSON keys and block submission on invalid JSON syntax

#### Scenario: Pre-save Test Connection reports inline green or red result without saving
- **WHEN** the user clicks `Test Connection` inside the Add/Edit modal
- **THEN** the client MUST call `POST /api/v1/companies/test` with `{ connector_type, connector_config_json }` and render an inline green banner (`sample_count` and `note`) when `ok == true` or an inline red banner (`error`) when `ok == false` without calling `POST` or `PATCH /api/v1/companies`

#### Scenario: Create validates ID slug and Edit locks ID while persisting changes
- **WHEN** the user enters `name` in Add mode, edits fields, and submits, vs. opening Edit mode on an existing company
- **THEN** Add mode MUST auto-derive and validate `id` against `^[a-z0-9][a-z0-9_-]*$` and call `POST /api/v1/companies` (surfacing `409`/`422` errors inline), while Edit mode MUST keep `id` locked/disabled and submit changes via `PATCH /api/v1/companies/{id}`

### Requirement: Cascade-Warning Delete Company Confirmation Dialog
Clicking `Delete` on a company row SHALL open a confirmation dialog clearly warning that deleting the company also cascades and removes its ingested jobs before issuing `DELETE /api/v1/companies/{id}`.

#### Scenario: Confirming deletion cascades removal and refreshes company and job caches
- **WHEN** the user clicks `Delete` on a company row and confirms deletion in the dialog
- **THEN** the client MUST call `DELETE /api/v1/companies/{id}`, close the dialog, invalidate `["companies"]` and `["jobs"]` queries, and remove that ID from any active expedition selection

#### Scenario: Canceling deletion closes the dialog with zero API calls
- **WHEN** the user opens the Delete confirmation dialog and clicks `Cancel`
- **THEN** the dialog MUST close without calling `DELETE /api/v1/companies/{id}`

### Requirement: Offline Mocked Verification Suite for Company Management UI
Automated Vitest component tests and Playwright E2E smoke tests SHALL verify URL auto-fill, connector-specific guided fields, `Advanced JSON` toggle, pre-save `Test Connection`, company creation, editing, enable toggling, single-company check, and delete confirmation offline using OpenAPI-typed mocked fixtures.

#### Scenario: Vitest and Playwright suites pass offline for company management workflows
- **WHEN** `make web-check` runs in CI or locally without a live backend
- **THEN** Vitest and Playwright MUST exercise the Add/Test/Edit/Toggle/Delete company workflows with zero external network requests
