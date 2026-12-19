# Spec Delta

## ADDED Requirements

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
