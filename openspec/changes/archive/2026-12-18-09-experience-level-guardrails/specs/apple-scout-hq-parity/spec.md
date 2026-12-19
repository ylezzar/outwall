# Spec Delta

## ADDED Requirements

### Requirement: Native Dossier Experience Guardrails Parity
The native macOS and iOS Dossier view SHALL display `effective_years_of_experience` and computed Green/Amber/Red year bands, allow editing optional decimal `years_of_experience` override plus `yoe_green_max_overage` and `yoe_amber_max_overage`, validate `amber >= green` and non-negative bounds inline, and persist edits via `PUT /api/v1/dossier`.

#### Scenario: Native Dossier displays effective YoE and validates overage bounds before save
- **WHEN** the user loads a Dossier with `effective_years_of_experience == 6`, `yoe_green_max_overage == 2`, and `yoe_amber_max_overage == 4`, then enters invalid overages (`amber < green`) or valid updated values and saves
- **THEN** invalid input MUST display an inline validation error without calling `PUT /api/v1/dossier`, while valid input MUST persist via `PUT /api/v1/dossier` and update displayed band previews (`Green: 0–8 yrs`, `Amber: 9–10 yrs`, `Red: 11+ yrs`), verified offline in `ScoutHQParityTests`
