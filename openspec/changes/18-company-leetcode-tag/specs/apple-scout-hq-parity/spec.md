# Spec Delta

## ADDED Requirements

### Requirement: Native Company LeetCode Badge, Toggle, and Add Form Control
The native `ExpeditionsView` SHALL display a violet `LeetCode` badge on company rows with `requiresLeetcode == true`, offer a toggle action backed by `PATCH /api/v1/companies/{id}` (refreshing inbox jobs after updates), and include a `"LeetCode Interviews"` toggle in `AddCompanySheet` wired to `POST /api/v1/companies`.

#### Scenario: Toggling company requires_leetcode persists via PATCH and refreshes inbox
- **WHEN** the user triggers the LeetCode toggle action on a company row in `ExpeditionsView` (via `ExpeditionViewModel.toggleCompanyRequiresLeetcode`)
- **THEN** the client MUST send `PATCH /api/v1/companies/{id}` with `{ "requires_leetcode": <flipped_value> }`, update the local company row on success, invoke `onCompaniesChanged` so job-level badges and filters refresh, and surface an error without mutating the row if the request fails

#### Scenario: AddCompanySheet creates a company with requires_leetcode set
- **WHEN** the user enables `"LeetCode Interviews"` in `AddCompanySheet` and taps `Add`
- **THEN** the client MUST send `POST /api/v1/companies` with `requires_leetcode: true` and refresh the company list, verified offline in `ScoutHQParityTests`
