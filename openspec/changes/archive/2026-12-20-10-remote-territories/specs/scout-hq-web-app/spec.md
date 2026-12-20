# Spec Delta

## Purpose

Expose `remote_only` territory configuration, one-click `Add Remote - Canada` and `Add Remote - US` presets, and `workplace_type` badges/filters in the Scout HQ Web/PWA client.

## ADDED Requirements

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
