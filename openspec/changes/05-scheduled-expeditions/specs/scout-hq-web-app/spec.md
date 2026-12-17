# Spec Delta

## MODIFIED Requirements

### Requirement: Slate Scout Regiment Theme and Responsive App Shell
The Web application SHALL present a dark-first Slate UI featuring Emerald (`Green Flare`), Amber (`Amber Flare`), and Crimson (`Red Flare`) semantic badges, a minimalist geometric wing mark, tabular numeric formatting for scores/salaries/telemetry, and responsive navigation across desktop and mobile viewports for `Flare Feed`, `Expeditions`, `Territories`, `Dossier`, and `Settings`.

#### Scenario: Desktop and mobile viewports render primary navigation for all four views
- **WHEN** a user opens the application on a desktop viewport (`>= 1024px`) or a mobile viewport (`< 768px`)
- **THEN** the shell MUST render the geometric wing brand mark and direct navigation links to `Flare Feed`, `Expeditions`, `Territories`, `Dossier`, and `Settings` using a sidebar/rail on desktop and a touch-friendly bottom navigation bar on mobile

#### Scenario: Semantic flare badges distinguish triage verdicts clearly
- **WHEN** a job row or detail header has `flare == "green"`, `"amber"`, or `"red"`
- **THEN** the UI MUST display a distinct Emerald (`Green Flare`), Amber (`Amber Flare`), or Crimson (`Red Flare`) badge with accessible text label and tabular score readout

### Requirement: Expeditions Control Center, Funnel Telemetry, and Company Health Checks
The Expeditions view SHALL allow launching expeditions across all enabled companies or a selected subset, triggering non-blocking `"Score All Pending"` backlog drains alongside live scoring queue progress and pause/resume controls, inspecting funnel telemetry and historical runs, and running live Company ATS source health checks.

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
