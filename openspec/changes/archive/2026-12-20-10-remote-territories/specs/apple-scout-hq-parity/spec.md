# Spec Delta

## Purpose

Maintain full Scout HQ parity in the native macOS and iOS SwiftUI client for `remote_only` territories, the one-click `Add Remote - Canada` and `Add Remote - US` presets, and `workplace_type` badges.

## ADDED Requirements

### Requirement: Native Remote-Only Territory Toggle, Preset, and Workplace Badges
The native Apple client SHALL support `remoteOnly` on `TerritoryDraft` with a `Toggle("Remote Only", ...)` in `TerritoryEditorSheet`, render a `Remote Only` badge in `TerritoriesView`, offer one-click `Add Remote - Canada` and `Add Remote - US` preset buttons when `remote_canada` / `remote_us` are absent, and render `Remote` / `Hybrid` badges in `FlareRowView` and `JobDetailView` when `workplace_type` is set.

#### Scenario: Native Territories presets and Remote Only toggle persist via PUT
- **WHEN** the user loads Territories without `remote_canada` / `remote_us`, taps `Add Remote - Canada` and/or `Add Remote - US` (or toggles `Remote Only` in `TerritoryEditorSheet`), and taps `Save`
- **THEN** the Canada draft MUST carry `remoteOnly == true` with the pre-filled Canadian remote patterns (`country: "CA"`, `currency: "CAD"`, `min_base_salary: 155000`, `priority: 7`), the US draft MUST carry `remoteOnly == true` with the pre-filled US remote patterns (`country: "US"`, `currency: "USD"`, `min_base_salary: 165000`, `priority: 8`), each MUST display a `Remote Only` badge in the list, and both MUST send `remote_only: true` via `PUT /api/v1/territories`, verified offline in `ScoutHQParityTests`

#### Scenario: Flare rows and detail view render Remote and Hybrid badges
- **WHEN** a job returned by `GET /api/v1/jobs` or `GET /api/v1/jobs/{id}` has `workplaceType == "remote"` or `"hybrid"`
- **THEN** `FlareRowView` and `JobDetailView` MUST display the matching `Remote` or `Hybrid` badge and omit it when `workplaceType` is `nil` or `"onsite"`, verified offline in `ScoutHQParityTests`
