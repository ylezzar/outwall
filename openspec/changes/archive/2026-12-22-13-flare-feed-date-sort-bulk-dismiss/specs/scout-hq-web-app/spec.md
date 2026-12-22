# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
