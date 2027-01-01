# Spec Delta

## MODIFIED Requirements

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
