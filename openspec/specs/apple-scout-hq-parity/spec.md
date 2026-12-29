# apple-scout-hq-parity Specification

## Purpose

Provide full Scout HQ Web parity inside the native Apple app across Expeditions and Company sources, Territories and compensation floors, Candidate Dossier and YAML import, recurring schedule settings, and the 3-step Resume Tailoring Studio with PDF preview and export.

## Requirements

### Requirement: Expeditions History, Source Health Checks, Company CRUD, and Queue Retry
The Expeditions workspace SHALL display run history with `"Score Pending"` triggers, full company source management (live health checks, enable/disable toggles, add, and delete), and scoring queue `"Retry Failed"` alongside `"Score All Pending"`, `"Pause"`, and `"Resume"`.

#### Scenario: User checks company sources, toggles status, adds, or deletes a company
- **WHEN** the user triggers `"Check All Sources"`, toggles a company's enabled state, adds a new company, or deletes a company
- **THEN** the client MUST invoke `POST /api/v1/companies/check`, `PATCH /api/v1/companies/{id}`, `POST /api/v1/companies`, or `DELETE /api/v1/companies/{id}` and refresh the displayed source list and health status

#### Scenario: User scores pending expedition roles or retries failed queue items
- **WHEN** an expedition has pending roles or the queue reports `failed_count > 0`
- **THEN** triggering `"Score Pending"` or `"Retry Failed"` MUST call `POST /api/v1/expeditions/{id}/score` or `POST /api/v1/scoring/queue/retry-failed` and refresh queue telemetry

### Requirement: Territories and Compensation Floors Editor
The Territories view SHALL display target territories with currency, `min_base_salary`, priority, and match/exclude patterns, validating non-empty slugs/labels and positive salary floors before saving via `PUT /api/v1/territories`.

#### Scenario: Territories validation blocks invalid floors and persists valid edits
- **WHEN** a user submits a territory with `min_base_salary <= 0` vs. valid updated territories
- **THEN** invalid input MUST fail inline before issuing a request, and valid edits MUST persist via `PUT /api/v1/territories`

### Requirement: Candidate Dossier Editor, Guardrails, and YAML Import
The Dossier view SHALL handle HTTP `404` as an onboarding prompt, support editing Dossier sections and `non_experience_guardrails` (`PUT /api/v1/dossier`), Quick-Add (`PATCH /api/v1/dossier`), and YAML import (`POST /api/v1/dossier/import-yaml`) while preserving drafts on `422` errors.

#### Scenario: Missing Dossier shows onboarding and invalid YAML preserves draft on 422
- **WHEN** `GET /api/v1/dossier` returns `404` or `POST /api/v1/dossier/import-yaml` returns `422`
- **THEN** `404` MUST render an onboarding state inviting YAML import or manual setup, and `422` MUST display the server detail error while keeping the user's pasted YAML intact

### Requirement: Recurring Expedition Schedule Editor in Settings
Settings SHALL allow viewing and updating the user's recurring expedition schedule (`enabled`, 5-field `cron_expression`, IANA `timezone`, company scope, `max_batch`, `auto_score`, `notify_enabled`, `notify_min_flare`) via `GET` and `PUT /api/v1/schedule`.

#### Scenario: Saving schedule updates next_run_at or surfaces 422 validation errors
- **WHEN** the user saves schedule settings via `PUT /api/v1/schedule`
- **THEN** `200 OK` MUST update displayed `next_run_at` and settings, while `422` MUST surface the validation detail without discarding edits

### Requirement: Three-Step Resume Tailoring Studio with PDF Preview and Export
Opening `"Tailor Resume"` from a job SHALL present session history and the 3-step tailoring workflow (`Skill Check` for 0–5 gap questions with Dossier learning toggles, `Generating`, and `Review & Apply` with native PDF preview, share export, interview prep, and `"Mark Applied with This Resume"`).

#### Scenario: User completes gap questions, previews tailored PDF, and marks job applied
- **WHEN** the user starts a session via `POST /api/v1/jobs/{id}/tailor/sessions`, confirms answers via `POST /api/v1/tailor/sessions/{sid}/confirm`, views the compiled PDF from `GET /api/v1/tailor/sessions/{sid}/pdf`, and taps `"Mark Applied with This Resume"`
- **THEN** the client MUST display the PDF preview and share export, and send `PATCH /api/v1/jobs/{id}/status` with `triage_status="applied"` and `applied_tailor_session_id == <sid>`

### Requirement: Native Dossier Experience Guardrails Parity
The native macOS and iOS Dossier view SHALL display `effective_years_of_experience` and computed Green/Amber/Red year bands, allow editing optional decimal `years_of_experience` override plus `yoe_green_max_overage` and `yoe_amber_max_overage`, validate `amber >= green` and non-negative bounds inline, and persist edits via `PUT /api/v1/dossier`.

#### Scenario: Native Dossier displays effective YoE and validates overage bounds before save
- **WHEN** the user loads a Dossier with `effective_years_of_experience == 6`, `yoe_green_max_overage == 2`, and `yoe_amber_max_overage == 4`, then enters invalid overages (`amber < green`) or valid updated values and saves
- **THEN** invalid input MUST display an inline validation error without calling `PUT /api/v1/dossier`, while valid input MUST persist via `PUT /api/v1/dossier` and update displayed band previews (`Green: 0–8 yrs`, `Amber: 9–10 yrs`, `Red: 11+ yrs`), verified offline in `ScoutHQParityTests`

### Requirement: Native Remote-Only Territory Toggle, Preset, and Workplace Badges
The native Apple client SHALL support `remoteOnly` on `TerritoryDraft` with a `Toggle("Remote Only", ...)` in `TerritoryEditorSheet`, render a `Remote Only` badge in `TerritoriesView`, offer one-click `Add Remote - Canada` and `Add Remote - US` preset buttons when `remote_canada` / `remote_us` are absent, and render `Remote` / `Hybrid` badges in `FlareRowView` and `JobDetailView` when `workplace_type` is set.

#### Scenario: Native Territories presets and Remote Only toggle persist via PUT
- **WHEN** the user loads Territories without `remote_canada` / `remote_us`, taps `Add Remote - Canada` and/or `Add Remote - US` (or toggles `Remote Only` in `TerritoryEditorSheet`), and taps `Save`
- **THEN** the Canada draft MUST carry `remoteOnly == true` with the pre-filled Canadian remote patterns (`country: "CA"`, `currency: "CAD"`, `min_base_salary: 155000`, `priority: 7`), the US draft MUST carry `remoteOnly == true` with the pre-filled US remote patterns (`country: "US"`, `currency: "USD"`, `min_base_salary: 165000`, `priority: 8`), each MUST display a `Remote Only` badge in the list, and both MUST send `remote_only: true` via `PUT /api/v1/territories`, verified offline in `ScoutHQParityTests`

#### Scenario: Flare rows and detail view render Remote and Hybrid badges
- **WHEN** a job returned by `GET /api/v1/jobs` or `GET /api/v1/jobs/{id}` has `workplaceType == "remote"` or `"hybrid"`
- **THEN** `FlareRowView` and `JobDetailView` MUST display the matching `Remote` or `Hybrid` badge and omit it when `workplaceType` is `nil` or `"onsite"`, verified offline in `ScoutHQParityTests`

### Requirement: Native Dossier Master YAML Export Action
The native macOS and iOS Dossier view SHALL provide an export action that calls `GET /api/v1/dossier/export-yaml`, decodes `DossierYamlExportResponse`, and lets the user copy or share/save the returned `master_experience.yaml` content locally, with loading and error state handling.

#### Scenario: Export action fetches and exposes downloadable YAML
- **WHEN** the user triggers the Dossier export action with a configured Dossier
- **THEN** the client MUST call `GET /api/v1/dossier/export-yaml`, decode `filename == "master_experience.yaml"` and `yaml_content`, expose the YAML text for copying, and make the exported file available for local share/save

#### Scenario: Export failure displays an error and clears loading state
- **WHEN** `GET /api/v1/dossier/export-yaml` returns `404 Not Found` or another error
- **THEN** the view model MUST stop its export loading state, set an error message from the API error, and keep the current Dossier unchanged

#### Scenario: Export view model behavior is verified offline
- **WHEN** offline Swift Testing runs `ScoutHQParityTests` with a mocked `OutwallAPIClientProtocol`
- **THEN** tests MUST verify export response decoding, the correct request path/method, loading and success state, and error handling with zero live network calls

### Requirement: Native Dossier Load and Save Preserve New Structured Fields
`DossierViewModel` SHALL store `publicationRecords` and `optionalAcademicExperience` decoded from `DossierResponse` and SHALL include both fields in the `DossierUpsertRequest` sent by `PUT /api/v1/dossier` so native saves do not clear them.

#### Scenario: Loading and saving a Dossier carries publication records and optional academic experience
- **WHEN** `DossierViewModel.loadDossier()` decodes a Dossier containing `publication_records` with authors and `optional_academic_experience` roles, and the user calls `saveDossier()`
- **THEN** the view model properties MUST hold the decoded values and the `PUT /api/v1/dossier` JSON body MUST include the same `publication_records` and `optional_academic_experience` fields

### Requirement: Native Company LeetCode Badge, Toggle, and Add Form Control
The native `ExpeditionsView` SHALL display a violet `LeetCode` badge on company rows with `requiresLeetcode == true`, offer a toggle action backed by `PATCH /api/v1/companies/{id}` (refreshing inbox jobs after updates), and include a `"LeetCode Interviews"` toggle in `AddCompanySheet` wired to `POST /api/v1/companies`.

#### Scenario: Toggling company requires_leetcode persists via PATCH and refreshes inbox
- **WHEN** the user triggers the LeetCode toggle action on a company row in `ExpeditionsView` (via `ExpeditionViewModel.toggleCompanyRequiresLeetcode`)
- **THEN** the client MUST send `PATCH /api/v1/companies/{id}` with `{ "requires_leetcode": <flipped_value> }`, update the local company row on success, invoke `onCompaniesChanged` so job-level badges and filters refresh, and surface an error without mutating the row if the request fails

#### Scenario: AddCompanySheet creates a company with requires_leetcode set
- **WHEN** the user enables `"LeetCode Interviews"` in `AddCompanySheet` and taps `Add`
- **THEN** the client MUST send `POST /api/v1/companies` with `requires_leetcode: true` and refresh the company list, verified offline in `ScoutHQParityTests`
