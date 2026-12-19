# Spec Delta

## Purpose

Maintain full Scout HQ parity in the native macOS and iOS SwiftUI client for `remote_only` territories, the one-click `Add Remote - Canada` preset, and `workplace_type` badges.

## ADDED Requirements

### Requirement: Native Remote-Only Territory Toggle, Preset, and Workplace Badges
The native Apple client SHALL support `remoteOnly` on `TerritoryDraft` with a `Toggle("Remote Only", ...)` in `TerritoryEditorSheet`, render a `Remote Only` badge in `TerritoriesView`, offer a one-click `Add Remote - Canada` preset button when `remote_canada` is absent, and render `Remote` / `Hybrid` badges in `FlareRowView` and `JobDetailView` when `workplace_type` is set.

#### Scenario: Native Territories preset and Remote Only toggle persist via PUT
- **WHEN** the user loads Territories without `remote_canada`, taps `Add Remote - Canada` (or toggles `Remote Only` in `TerritoryEditorSheet`), and taps `Save`
- **THEN** the draft MUST carry `remoteOnly == true` with the pre-filled Canadian remote patterns, display a `Remote Only` badge in the list, and send `remote_only: true` via `PUT /api/v1/territories`, verified offline in `ScoutHQParityTests`

#### Scenario: Flare rows and detail view render Remote and Hybrid badges
- **WHEN** a job returned by `GET /api/v1/jobs` or `GET /api/v1/jobs/{id}` has `workplaceType == "remote"` or `"hybrid"`
- **THEN** `FlareRowView` and `JobDetailView` MUST display the matching `Remote` or `Hybrid` badge and omit it when `workplaceType` is `nil` or `"onsite"`, verified offline in `ScoutHQParityTests`
