# scout-hq-web-app Specification

## Purpose

Provide a responsive, keyboard-first dark-mode Web command center ("Scout HQ") under `web/` whose TypeScript API contracts are generated directly from the backend OpenAPI 3.1 schema, enabling rapid job Flare triage, Expedition launching and telemetry inspection, Territory compensation floor tuning, and Dossier management.

## Requirements

### Requirement: OpenAPI-Generated TypeScript Contract and Drift Verification
The `web/` client SHALL generate all REST request, response, and path TypeScript types directly from `docs/openapi.json` without hand-written duplicate API DTOs, and SHALL expose a typegen drift check that fails if the generated types differ from `docs/openapi.json`.

#### Scenario: Generated types match docs/openapi.json without drift
- **WHEN** a developer or CI job runs the OpenAPI TypeScript generation check against `docs/openapi.json`
- **THEN** the generated contract file MUST compile under strict TypeScript with zero errors and match the committed output byte-for-byte

#### Scenario: API error responses surface structured status and detail messages
- **WHEN** any backend endpoint returns a `400`, `404`, or `422` JSON error response
- **THEN** the typed API client MUST raise a structured error containing the HTTP status code and parsed `detail` message so views display actionable feedback without crashing

### Requirement: Slate Scout Regiment Theme and Responsive App Shell
The Web application SHALL present a dark-first Slate UI featuring Emerald (`Green Flare`), Amber (`Amber Flare`), and Crimson (`Red Flare`) semantic badges, a minimalist geometric wing mark, tabular numeric formatting for scores/salaries/telemetry, and responsive navigation across desktop and mobile viewports for `Flare Feed`, `Expeditions`, `Territories`, `Dossier`, and `Settings`.

#### Scenario: Desktop and mobile viewports render primary navigation for all four views
- **WHEN** a user opens the application on a desktop viewport (`>= 1024px`) or a mobile viewport (`< 768px`)
- **THEN** the shell MUST render the geometric wing brand mark and direct navigation links to `Flare Feed`, `Expeditions`, `Territories`, `Dossier`, and `Settings` using a sidebar/rail on desktop and a touch-friendly bottom navigation bar on mobile

#### Scenario: Semantic flare badges distinguish triage verdicts clearly
- **WHEN** a job row or detail header has `flare == "green"`, `"amber"`, or `"red"`
- **THEN** the UI MUST display a distinct Emerald (`Green Flare`), Amber (`Amber Flare`), or Crimson (`Red Flare`) badge with accessible text label and tabular score readout

### Requirement: Flare Feed View, Filtering, and Split-Pane Inspector
The Flare Feed (Home) view SHALL provide five triage tabs (`Green Flares`, `Amber Flares`, `Saved`, `Applied`, `Red Flares`), filter controls for `Territory`, `Company`, `Salary Status`, and `Search`, a paginated job list, and a split-pane inspector displaying full job metadata and Stage-3 AI evaluation fields.

#### Scenario: Triage tabs query the backend with deterministic flare and status parameters
- **WHEN** the user selects each Flare Feed tab
- **THEN** the client MUST query `GET /api/v1/jobs` with:
  - `Green Flares`: `flare=green` and `triage_status=scored`
  - `Amber Flares`: `flare=amber` and `triage_status=scored`
  - `Saved`: `triage_status=saved`
  - `Applied`: `triage_status=applied`
  - `Red Flares`: `flare=red` and `triage_status=scored`

#### Scenario: Territory, Company, Salary Status, and Search filters narrow the Flare Feed
- **WHEN** the user selects a Territory, Company, or Salary Status (`meets_floor`, `straddles_floor`, `unlisted`, `below_floor`) or types a search query
- **THEN** the client MUST pass `territory_id`, `company_id`, `salary_status`, and debounced `search` parameters to `GET /api/v1/jobs`, reset pagination offset to `0`, and allow clearing all filters back to defaults

#### Scenario: Split-pane inspector renders full JD, Stage-3 evaluation, and notes editor
- **WHEN** the user selects a job in the Flare Feed list (desktop split-pane or mobile detail drawer)
- **THEN** the client MUST fetch `GET /api/v1/jobs/{id}` and display the job title, company, locations, salary range vs. regional floor (`min_base_floor` / `floor_currency`), `Why Fit`, `Main Gap`, `Dealbreakers`, `Tailor Angle` (`resume_angle`), full job description (`description_text`), external posting link, and an editable `notes` field persisted via `PATCH /api/v1/jobs/{id}/status`

### Requirement: Keyboard-First Triage Shortcuts
The Flare Feed SHALL support single-key keyboard shortcuts for rapid triage while strictly ignoring shortcuts when focus resides inside form controls or when modifier keys are held.

#### Scenario: Navigation and triage shortcuts operate on the active job
- **WHEN** focus is outside any input, textarea, select, or contenteditable element on the Flare Feed
- **THEN**:
  - Pressing `j` MUST move selection to the next job in the list (or first job if none is selected)
  - Pressing `k` MUST move selection to the previous job
  - Pressing `s` MUST call `PATCH /api/v1/jobs/{id}/status` with `triage_status: "saved"`
  - Pressing `a` MUST call `PATCH /api/v1/jobs/{id}/status` with `triage_status: "applied"`
  - Pressing `x` MUST call `PATCH /api/v1/jobs/{id}/status` with `triage_status: "dismissed"` and advance selection to the next remaining item
  - Pressing `o` MUST open the selected job's `url` in a new tab with `noopener,noreferrer`
  - Pressing `/` MUST focus the search input and `?` MUST toggle the keyboard shortcuts help overlay

#### Scenario: Typing inside search or notes inputs suppresses single-key shortcuts
- **WHEN** the user focuses the Search input or the Inspector `notes` textarea and types `j`, `k`, `s`, `a`, `x`, or `o`
- **THEN** the characters MUST enter the text field normally and MUST NOT trigger job navigation, status mutations, or external tab opens

#### Scenario: Failed triage mutation rolls back optimistic state and alerts the user
- **WHEN** a keyboard or button triage action (`s`, `a`, `x`) fails with a network or HTTP error
- **THEN** the UI MUST revert any optimistic selection or status change and display an error notification

### Requirement: Expeditions Control Center, Funnel Telemetry, and Company Health Checks
The Expeditions view SHALL allow launching expeditions across all enabled companies or a selected subset, triggering non-blocking `"Score All Pending"` backlog drains alongside live scoring queue progress and pause/resume controls, inspecting funnel telemetry and historical runs, and managing tracked Company ATS Sources (add, edit, test, check, toggle, and delete).

#### Scenario: Launching an expedition runs ingestion and renders funnel telemetry
- **WHEN** the user selects all enabled companies or specific companies, sets `max_batch`, and clicks `Launch Expedition`
- **THEN** the client MUST disable duplicate submission while calling `POST /api/v1/expeditions`, and upon completion MUST render the funnel telemetry card (`Fetched → Unseen → Territory → Pre-Filtered → Flares`) including `salary_rejected`, `queued_for_scoring`, and per-company errors AND immediately refetch `GET /api/v1/scoring/queue` (without waiting for the 30-second idle poll interval) so `ScoringQueueBanner` and the navigation queue indicator appear immediately when jobs are queued

#### Scenario: Scoring pending flares updates expedition scoring summary
- **WHEN** an expedition has `ready_for_flare > 0` or `pending_flare` jobs exist and the user triggers `Score Pending Flares` or `Score All Pending`
- **THEN** the client MUST call `POST /api/v1/expeditions/{id}/score` or `POST /api/v1/scoring/score-all` (`202 Accepted`) and display either the expedition scoring summary or the live background scoring queue progress bar

#### Scenario: Company source health checks and enable toggles update source status
- **WHEN** the user clicks `Check Sources` (or checks a single company) or toggles a company's enabled switch
- **THEN** the client MUST call `POST /api/v1/companies/check` (rendering `ok`, `sample_count`, `note`, and `error` per company) or `PATCH /api/v1/companies/{id}` and refresh the company list

### Requirement: Territories and Compensation Floors Editor
The Territories & Comp Floors view SHALL display the user's configured target regions and allow creating, editing, reordering, and removing regions with currency-specific (`CAD`/`USD`) minimum base salary floors persisted via `PUT /api/v1/territories`.

#### Scenario: Editing and saving territories persists regional comp floors
- **WHEN** the user adds or edits a territory's `label`, `slug`, `country`, `currency` (`CAD` or `USD`), `min_base_salary`, `priority`, `patterns_json`, `exclude_patterns_json`, or `state_abbrev` and clicks `Save Territories`
- **THEN** the client MUST validate non-empty required fields and non-negative integer salary floors, send `PUT /api/v1/territories`, and display confirmation with the persisted server response

#### Scenario: Invalid territory input prevents save and highlights the field error
- **WHEN** the user enters a negative `min_base_salary` or duplicate/blank `slug` and attempts to save
- **THEN** the client MUST block submission and highlight the offending validation rule inline

### Requirement: Candidate Dossier Editor and Runtime YAML Import
The Dossier view SHALL support viewing and editing the user's structured Dossier (`headline`, `summary`, `work_authorization`, `role_archetypes`, categorized `skills`, `experience_highlights`, `verified_facts`, and `non_experience_guardrails`), incremental appends, and importing runtime YAML files.

#### Scenario: Missing dossier (404) presents guided onboarding and YAML import
- **WHEN** `GET /api/v1/dossier` returns `404 Not Found`
- **THEN** the Dossier view MUST display a clean empty-state onboarding screen allowing the user either to initialize a structured Dossier form via `PUT /api/v1/dossier` or import a runtime YAML document via `POST /api/v1/dossier/import-yaml`

#### Scenario: Importing runtime YAML populates the Dossier and surfaces 422 errors safely
- **WHEN** the user selects a local `.yaml`/`.yml` file (read client-side in memory) or pastes YAML content and clicks `Import YAML`
- **THEN** the client MUST send `{ yaml_content }` to `POST /api/v1/dossier/import-yaml`, replace the displayed Dossier state upon `200 OK`, and on `422 Unprocessable Entity` display the backend error without discarding the user's pasted/draft input

#### Scenario: Editing structured sections and guardrails persists via PUT and PATCH
- **WHEN** the user updates work authorization flags, role archetypes, or non-experience guardrails (`do_not_claim`, `do_not_ask_again`, `require_mandatory_context`) and clicks `Save Dossier`, or submits a quick-add skill/fact/guardrail
- **THEN** the client MUST invoke `PUT /api/v1/dossier` for full edits or `PATCH /api/v1/dossier` for incremental additions and reflect the updated `updated_at` timestamp and flattened `verified_skills`

### Requirement: Offline Mocked-Fixture Verification Suite
All automated frontend unit, component, and end-to-end smoke tests MUST run deterministically offline against mocked JSON fixtures conforming to `docs/openapi.json` with zero live backend or external network requests.

#### Scenario: Vitest and Playwright suites pass with external network blocked
- **WHEN** the Vitest test suite and Playwright smoke tests execute in CI or locally without a running backend
- **THEN** all external network requests MUST be blocked/mocked via deterministic OpenAPI-typed fixtures, and tests MUST verify Flare Feed tabs/filters/keyboard shortcuts, Expeditions launch/telemetry/health checks, Territories comp floor editing, Dossier editing/YAML import, and PWA manifest/meta presence

### Requirement: Flare Inspector Tailor Resume Entry Point and Badge
The Flare Feed Inspector (`JobInspector`) SHALL display a `"Tailor Resume"` button for any selected job and a tailored-resume badge when one or more completed or saved tailor sessions exist for that job (and job list items SHALL show a compact tailored indicator when `tailored_resume_count > 0`).

#### Scenario: Inspector renders Tailor Resume action and tailored badge
- **WHEN** the user inspects a job with `tailored_resume_count == 0` vs. a job with `tailored_resume_count == 2`
- **THEN** both views MUST display the `"Tailor Resume"` button, and the second job MUST show a badge indicating `2` tailored resume versions exist (plus an `"Applied w/ Tailored"` indicator when `applied_tailor_session_id` is set)

### Requirement: Three-Step Resume Tailoring Studio Drawer
Clicking `"Tailor Resume"` SHALL open an accessible Tailoring Studio dialog (`role="dialog"`) that suppresses Flare Feed single-key triage shortcuts while open and guides the user through three steps: Skill Check (0–5 fast gap cards with `Yes`, `Adjacent`, and `No` actions/toggles), Generating (progress and error/retry state), and Review & Apply (embedded PDF preview, recruiter-clean Download button, `Interview Talking Points` tab, version switcher, and one-click `"Mark Applied"`).

#### Scenario: User completes Skill Check, previews 1-page PDF, views talking points, and marks applied
- **WHEN** the user clicks `"Tailor Resume"` on a job, answers 2 gap cards (`Yes, I have this` + `Save to Dossier` on one, `No` + `Don't ask again` on the other), and submits
- **THEN** the drawer MUST show the Generating progress state, transition to Review & Apply with an embedded PDF preview, recruiter-clean Download link, `Interview Talking Points` tab, and clicking `"Mark Applied"` MUST call `PATCH /api/v1/jobs/{id}/status` with `triage_status: "applied"` and `applied_tailor_session_id`, refreshing the job list, inspector, and Dossier query caches

#### Scenario: Single-key shortcuts are suppressed inside the Tailoring Studio dialog
- **WHEN** the Tailoring Studio dialog (`role="dialog"`) is open and the user types `j`, `k`, `s`, `a`, `x`, or `o` inside a 1-line detail input
- **THEN** the characters MUST enter the input normally and MUST NOT change the selected job or trigger Flare Feed triage mutations

#### Scenario: Existing tailor sessions open directly in Review & Apply with option to start a new version
- **WHEN** the user clicks `"Tailor Resume"` on a job that already has completed tailor session versions
- **THEN** the drawer MUST allow immediately reviewing existing versions (PDF preview, download, talking points) or starting a new tailoring pass (`POST /api/v1/jobs/{job_id}/tailor/sessions`)

### Requirement: Offline Mocked Tailoring Studio Verification Suite
Automated Vitest component tests and Playwright E2E smoke tests SHALL verify the `"Tailor Resume"` button/badge, 3-step Skill Check -> Generating -> Review & Apply flow, Talking Points tab, recruiter-clean PDF download trigger, and `"Mark Applied"` linking offline using mocked OpenAPI-typed JSON and PDF fixtures.

#### Scenario: Vitest and Playwright pass offline for Tailoring Studio workflows
- **WHEN** `make web-check` runs in CI or locally without a live backend
- **THEN** Vitest and Playwright MUST exercise the Tailoring Studio drawer, gap toggles, PDF preview/download, talking points, and `"Mark Applied"` state updates with zero external network requests

### Requirement: Settings Panel for Recurring Schedule, Notifications, and Scoring Pipeline
The `/settings` view SHALL allow configuring the recurring schedule (`enabled`, cron preset or custom 5-field `cron_expression`, IANA `timezone`, company scope, `max_batch`, `auto_score`, `notify_enabled`, `notify_min_flare`), displaying read-only non-secret notification channel availability and fallback chain summary, and triggering `"Send Test Notification"`.

#### Scenario: Saving schedule settings persists via PUT /api/v1/schedule and surfaces validation errors
- **WHEN** the user updates the schedule cron expression and IANA timezone on `/settings` and clicks `Save Schedule`
- **THEN** the client MUST submit `PUT /api/v1/schedule`, display the updated `next_run_at`, and show inline `422` detail feedback if the backend rejects an invalid cron or timezone

#### Scenario: Triggering Send Test Notification displays per-channel status feedback
- **WHEN** the user clicks `Send Test Notification` on `/settings`
- **THEN** the client MUST call `POST /api/v1/notifications/test` and render per-channel pass/fail status badges without exposing any secret URLs or credentials

### Requirement: Live Background Scoring Progress and Streaming Flare Feed Refresh
The Web application SHALL display live background scoring queue status (queued, in-flight, failed, active model, cooldown countdown, and Pause/Resume/Retry controls) and poll `GET /api/v1/scoring/queue` while active, invalidating Flare Feed job queries as completed counts advance so newly scored Flares appear automatically.

#### Scenario: Active queue status streams newly scored Flares into the Flare Feed
- **WHEN** the background scoring queue reports active or cooling-down work and `completed_in_run` increases across poll ticks
- **THEN** the UI MUST show live queue status with working Pause/Resume actions and invalidate `["jobs"]` queries so newly scored Flares appear in the Flare Feed without manual page reload

### Requirement: Offline Mocked Verification for Settings and Background Queue
Automated Vitest component tests and Playwright E2E smoke tests SHALL verify `/settings` schedule persistence, `"Send Test Notification"`, `"Score All Pending"`, live queue pause/resume/cooldown status, and streaming Flare Feed updates offline using OpenAPI-typed mocked JSON fixtures.

#### Scenario: Vitest and Playwright pass offline for Settings and Background Queue workflows
- **WHEN** `make web-check` runs in CI or locally without a live backend
- **THEN** Vitest and Playwright MUST exercise `/settings`, schedule save, test notification, `"Score All Pending"`, queue pause/resume, and Flare Feed refresh with zero external network requests

### Requirement: Company ATS Portals Management List
The `Company ATS Sources` section on `/expeditions` SHALL render every tracked portal with its `name`, `id`, `connector_type` badge, `broad_portal` indicator badge, `last_checked_at` timestamp, health status pill (`OK` / `Error` with error tooltip / `Unchecked`), enabled switch, single-company `Check` button, `Edit` button, `Delete` button, and an `Add Company` button.

#### Scenario: Portal rows display metadata badges, last-checked timestamp, and health pill states
- **WHEN** the company list includes a checked healthy portal, a checked failing portal with `last_error`, an unchecked portal (`last_checked_at: null`, `last_error: null`), and a `broad_portal: true` portal
- **THEN** the UI MUST display `id`, `connector_type`, a `Broad Portal` badge where `broad_portal == true`, formatted `last_checked_at` (or `"Never checked"`), and distinct `OK`, `Error` (with accessible error tooltip and message), and `Unchecked` health pills

#### Scenario: Single-company Check probes only the selected company
- **WHEN** the user clicks `Check` on a single company row
- **THEN** the client MUST call `POST /api/v1/companies/check` with `{ company_ids: [id] }` and update that row's health status (`sample_count`, `note`, or `error`) without checking other companies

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

### Requirement: Dossier Experience and Seniority Guardrails Editor
The Dossier view SHALL include an `Experience & Seniority Guardrails` section displaying `effective_years_of_experience`, an optional decimal `years_of_experience` override input, `yoe_green_max_overage` and `yoe_amber_max_overage` inputs, and live Emerald/Amber/Crimson policy preview pills, validating bounds inline before calling `PUT /api/v1/dossier`.

#### Scenario: Live band preview pills reflect effective YoE and overage thresholds
- **WHEN** a loaded dossier has `effective_years_of_experience == 6`, `yoe_green_max_overage == 2`, and `yoe_amber_max_overage == 4` (or the user edits the override/overage inputs)
- **THEN** the section MUST display the auto-computed placeholder when override is blank and live tabular preview pills showing `Green: 0–8 yrs`, `Amber: 9–10 yrs`, and `Red: 11+ yrs`

#### Scenario: Invalid overage input blocks save and displays inline error
- **WHEN** the user enters a negative overage or sets `yoe_amber_max_overage < yoe_green_max_overage` and clicks `Save Dossier`
- **THEN** the UI MUST show an inline validation error and MUST NOT issue `PUT /api/v1/dossier`

#### Scenario: Valid YoE override and overage edits persist via PUT and pass offline verification
- **WHEN** the user enters `years_of_experience: 5.75` (or clears it to auto-compute), updates overage thresholds, and clicks `Save Dossier`
- **THEN** the UI MUST send the updated fields via `PUT /api/v1/dossier`, refresh the displayed `effective_years_of_experience` and preview pills from the server response, and pass offline Vitest and Playwright verification

### Requirement: Remote-Only Territory Toggle and Remote Presets
The Territories view (`TerritoriesPage.tsx`) SHALL provide a `Remote Only` toggle per territory, render a `Remote Only` badge on enabled rows, and display one-click `Add Remote - Canada` and `Add Remote - US` preset buttons whenever no territory with `slug == "remote_canada"` or `slug == "remote_us"` is present in the draft list, persisting changes via `PUT /api/v1/territories`.

#### Scenario: One-click Add Remote - Canada preset appends pre-configured remote_only territory
- **WHEN** the user loads `/territories` without a `remote_canada` entry and clicks `Add Remote - Canada`
- **THEN** the UI MUST append a `remote_canada` draft with `remote_only: true`, `country: "CA"`, `currency: "CAD"`, `min_base_salary: 155000`, priority `7`, Canadian match patterns, and `state_abbrev: ""`, hide the preset button while `remote_canada` is present, and persist `remote_only: true` on `Save Territories`

#### Scenario: One-click Add Remote - US preset appends pre-configured remote_only territory
- **WHEN** the user loads `/territories` without a `remote_us` entry and clicks `Add Remote - US`
- **THEN** the UI MUST append a `remote_us` draft with `remote_only: true`, `country: "US"`, `currency: "USD"`, `min_base_salary: 165000`, priority `8`, United States match patterns (`united states`, `usa`, `u.s.a.`, `u.s.`, `us`), and `state_abbrev: ""`, hide the preset button while `remote_us` is present, and persist `remote_only: true` on `Save Territories`

#### Scenario: Toggling Remote Only updates badge and persists via PUT
- **WHEN** the user toggles `Remote Only` on a territory card and clicks `Save Territories`
- **THEN** the card MUST display or hide the `Remote Only` badge immediately and submit the updated `remote_only` boolean in the `PUT /api/v1/territories` payload, verified offline in Vitest and Playwright

### Requirement: Workplace Type Badges and Filter in Flare Feed
The Flare Feed SHALL display a compact `Remote` or `Hybrid` pill when a job's `workplace_type` is `"remote"` or `"hybrid"` and SHALL provide a `Workplace` filter dropdown wired to `GET /api/v1/jobs?workplace_type=...`.

#### Scenario: Job list items and inspector display Remote and Hybrid workplace pills
- **WHEN** a job summary or detail has `workplace_type == "remote"` or `"hybrid"` (versus `"onsite"` or `null`)
- **THEN** `JobListItem` and the Flare Feed inspector MUST render a distinct `Remote` or `Hybrid` badge and omit the badge when `workplace_type` is `null` or `"onsite"`

#### Scenario: Workplace dropdown filters Flare Feed via API query parameter
- **WHEN** the user selects `Remote`, `Hybrid`, or `On-site` in the Flare Feed `Workplace` dropdown
- **THEN** the client MUST pass `workplace_type=remote|hybrid|onsite` to `GET /api/v1/jobs`, reset pagination offset to `0`, and clear the parameter when reset to `All`, verified offline in Vitest and Playwright

### Requirement: Dossier Master YAML Export Action and Browser Download
The Dossier view SHALL provide an `Export Master YAML` button next to the runtime YAML import card that calls `GET /api/v1/dossier/export-yaml` and downloads `master_experience.yaml` from the returned `yaml_content`, while showing loading, success, and error feedback and leaving import behavior unchanged.

#### Scenario: Clicking Export Master YAML downloads the returned YAML file
- **WHEN** the user has a configured Dossier on the Dossier view and clicks `Export Master YAML`
- **THEN** the client MUST call `GET /api/v1/dossier/export-yaml`, create a browser file download named `master_experience.yaml` with the exact `yaml_content` body, and display a success status message

#### Scenario: Export shows loading state and prevents duplicate clicks
- **WHEN** the export request is in flight after the user clicks `Export Master YAML`
- **THEN** the button MUST be disabled and show a loading label until the request completes

#### Scenario: Export failure surfaces an error without losing Dossier state
- **WHEN** `GET /api/v1/dossier/export-yaml` returns `404 Not Found` or another HTTP/network error
- **THEN** the view MUST display an alert with the API error detail and keep the Dossier form and YAML import draft unchanged

#### Scenario: Existing YAML import behavior remains unchanged
- **WHEN** the user imports YAML through the import card while the export action exists
- **THEN** the client MUST continue posting `{ yaml_content }` to `POST /api/v1/dossier/import-yaml` and preserve pasted drafts on `422` errors as before

### Requirement: Dossier UI Save Preserves New Structured Fields
The Dossier edit draft SHALL carry `publication_records` and `optional_academic_experience` from the loaded `DossierResponse` into the `PUT /api/v1/dossier` payload so saving other fields in the Web UI never wipes publication authors or optional academic roles.

#### Scenario: Saving the Web Dossier form preserves publication records and optional academic roles
- **WHEN** a user loads a Dossier containing `publication_records` and `optional_academic_experience`, changes headline or YoE fields, and clicks `Save Dossier`
- **THEN** the `PUT /api/v1/dossier` request body MUST include the unchanged `publication_records` and `optional_academic_experience` values from the loaded Dossier

### Requirement: Flare Feed Newest-First Date Order and Date Labels
Every Flare Feed tab SHALL request jobs in newest listed-date order (`sort=posted_desc`) and SHALL display each job's listed date. Jobs without a posted date SHALL show a `Date not listed` label and appear at the top of the list.

#### Scenario: Every tab requests newest-first posted-date order
- **WHEN** the user opens Green Flares, Amber Flares, Saved, Applied, or Red Flares, with or without active filters
- **THEN** every `GET /api/v1/jobs` request MUST include `sort=posted_desc` together with the tab's `flare`/`triage_status` parameters and active filters

#### Scenario: Dated jobs show their listed date in the row and inspector header
- **WHEN** a job has `posted_at == "2026-12-10T00:00:00Z"`
- **THEN** its Flare Feed list row and the inspector header MUST display `Dec 10, 2026` (UTC calendar date)

#### Scenario: Undated jobs show a Date not listed label and stay at the top
- **WHEN** the first items returned by `GET /api/v1/jobs?sort=posted_desc` have `posted_at == null`
- **THEN** each such row and the inspector header MUST show `Date not listed` in place of a date, and the client MUST preserve the server order without moving undated jobs to the bottom

### Requirement: Bulk Dismiss Remaining Jobs with Confirmation Dialog
Green, Amber, and Red Flare tabs SHALL offer a `Dismiss all` button that opens a confirmation dialog naming the exact job count and scope before calling `POST /api/v1/jobs/dismiss-bulk`. Cancel SHALL have default focus, no keyboard shortcut SHALL trigger the action, and success SHALL show a result message.

#### Scenario: Dismiss all button appears only on triage tabs and opens a scoped confirmation
- **WHEN** the user views Green Flares, Amber Flares, Red Flares, Saved, or Applied
- **THEN** the three triage tabs MUST show a `Dismiss all` button that is disabled when `total == 0`, Saved and Applied MUST NOT show the button, and clicking it MUST open a `role="dialog"` modal stating the exact count and scope (tab name plus each active filter) without calling the API yet

#### Scenario: Cancel is the default focus and no shortcut opens or confirms the action
- **WHEN** the confirmation dialog is open, or the user presses `x`, `Escape`, or clicks `Cancel` while it is open
- **THEN** focus MUST start on `Cancel`, `Escape` and `Cancel` MUST close the dialog with zero API calls, and single-key triage shortcuts (including `x`) MUST NOT open or confirm the dialog

#### Scenario: Confirming dismisses every matching job across all pages and shows the result
- **WHEN** the user confirms the dialog on Amber Flares with `company_id=apple` and 318 matching jobs
- **THEN** the client MUST call `POST /api/v1/jobs/dismiss-bulk` with `flare=amber`, `triage_status=scored`, `company_id=apple`, and any active `territory_id`, `salary_status`, `workplace_type`, and `search` filters; on `200 OK` it MUST close the dialog, refresh the job queries, clear the selection when the selected job is gone, and show a result message with the returned dismissed count

#### Scenario: Bulk dismiss failure surfaces an error and keeps the list unchanged
- **WHEN** `POST /api/v1/jobs/dismiss-bulk` returns an HTTP or network error
- **THEN** the dialog MUST show an error alert with the API detail, MUST NOT optimistically remove jobs from the list, and the user MUST be able to retry or cancel

### Requirement: Company LeetCode Switch and Badge in Company Management
The Web `CompanyFormModal` SHALL provide a `"LeetCode Interviews"` switch mapped to `requires_leetcode` for both creating and editing companies, and `CompanySourcesSection` SHALL render a violet `LeetCode` badge on company rows where `requires_leetcode` is `true`.

#### Scenario: Adding and editing a company persists requires_leetcode
- **WHEN** the user opens `Add Company` (or `Edit` on an existing company), toggles the `"LeetCode Interviews"` switch, and saves
- **THEN** the client MUST send `requires_leetcode` in the `POST /api/v1/companies` or `PATCH /api/v1/companies/{id}` request body and refresh company and job query caches so job-level badges and filters reflect the change

#### Scenario: Company rows render violet LeetCode badge only when flagged
- **WHEN** `CompanySourcesSection` displays a company with `requires_leetcode: true` alongside one with `requires_leetcode: false`
- **THEN** the flagged row MUST display a violet `LeetCode` badge and the unflagged row MUST omit it

### Requirement: Flare Feed LeetCode Badges and Hide LeetCode Filter
The Web Flare Feed SHALL render a violet `LeetCode` badge on `JobListItem` and in the `JobInspector` header when `job.requires_leetcode` is `true`, and SHALL provide a `"Hide LeetCode"` toggle button in the filter bar wired to `requires_leetcode=false` across both job listing and bulk dismissal.

#### Scenario: Job list items and inspector show LeetCode badge only when required
- **WHEN** the Flare Feed renders a job with `requires_leetcode: true` and a job with `requires_leetcode: false`
- **THEN** both `JobListItem` and `JobInspector` MUST display a violet `LeetCode` badge for the `true` job and omit the badge for the `false` job

#### Scenario: Hide LeetCode button toggles API filter, resets pagination, and clears cleanly
- **WHEN** the user clicks the `"Hide LeetCode"` toggle button on the Flare Feed filter bar, then clicks `Clear`
- **THEN** enabling the toggle MUST set `aria-pressed="true"`, reset `offset` to `0`, and include `requires_leetcode=false` in `GET /api/v1/jobs`; clicking it again or clicking `Clear` MUST restore `aria-pressed="false"` and omit `requires_leetcode` from the request

#### Scenario: Hide LeetCode filter propagates into Dismiss all confirmation and request
- **WHEN** the user activates `"Hide LeetCode"` on Green, Amber, or Red Flares and opens the `Dismiss all` confirmation dialog and confirms
- **THEN** the dialog scope labels MUST include `"Hide LeetCode"` (or `"LeetCode: Hidden"`), and confirming MUST pass `requires_leetcode=false` to `POST /api/v1/jobs/dismiss-bulk`

### Requirement: Offline Mocked Verification for LeetCode Tag Workflows
Automated Vitest component tests and Playwright E2E smoke tests SHALL verify the `"LeetCode Interviews"` company switch, company/job `LeetCode` badges, `"Hide LeetCode"` filter toggle, `Clear` reset, and `Dismiss all` scope propagation offline using OpenAPI-typed mocked JSON fixtures.

#### Scenario: Vitest and Playwright pass offline for LeetCode tag features
- **WHEN** `make web-check` runs locally or in CI without a live backend
- **THEN** Vitest and Playwright MUST verify company modal toggling, company row badges, job row/inspector badges, `"Hide LeetCode"` filtering, and bulk-dismiss scoping with zero external network requests
