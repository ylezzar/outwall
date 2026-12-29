# Spec Delta

## ADDED Requirements

### Requirement: Company LeetCode Switch and Badge in Company Management
The Web `CompanyFormModal` SHALL provide a `"LeetCode Interviews"` switch mapped to `requires_leetcode` for both creating and editing companies, and `CompanySourcesSection` SHALL render a violet `LeetCode` badge on company rows where `requires_leetcode` is `true`.

#### Scenario: Adding and editing a company persists requires_leetcode
- **WHEN** the user opens `Add Company` (or `Edit` on an existing company), toggles the `"LeetCode Interviews"` switch, and saves
- **THEN** the client MUST send `requires_leetcode` in the `POST /api/v1/companies` or `PATCH /api/v1/companies/{id}` request body and refresh company and job query caches so job-level badges and filters reflect the change

#### Scenario: Company rows render violet LeetCode badge only when flagged
- **WHEN** `CompanySourcesSection` displays a company with `requires_leetcode: true` alongside one with `requires_leetcode: false`
- **THEN** the flagged row MUST display a violet `LeetCode` badge and the unflagged row MUST omit it

### Requirement: Flare Feed LeetCode Badges and Hide LeetCode Filter
The Web Flare Feed SHALL render a violet `LeetCode` badge on `JobListItem` and in the `JobInspector` header when `job.requires_leetcode` is `true`, and SHALL provide a `"Hide LeetCode"` toggle button in the filter bar wired to `requires_leetcode=false` across both job listing and bulk dismissal.

#### Scenario: Job list items and inspector show LeetCode badge only when required
- **WHEN** the Flare Feed renders a job with `requires_leetcode: true` and a job with `requires_leetcode: false`
- **THEN** both `JobListItem` and `JobInspector` MUST display a violet `LeetCode` badge for the `true` job and omit the badge for the `false` job

#### Scenario: Hide LeetCode button toggles API filter, resets pagination, and clears cleanly
- **WHEN** the user clicks the `"Hide LeetCode"` toggle button on the Flare Feed filter bar, then clicks `Clear`
- **THEN** enabling the toggle MUST set `aria-pressed="true"`, reset `offset` to `0`, and include `requires_leetcode=false` in `GET /api/v1/jobs`; clicking it again or clicking `Clear` MUST restore `aria-pressed="false"` and omit `requires_leetcode` from the request

#### Scenario: Hide LeetCode filter propagates into Dismiss all confirmation and request
- **WHEN** the user activates `"Hide LeetCode"` on Green, Amber, or Red Flares and opens the `Dismiss all` confirmation dialog and confirms
- **THEN** the dialog scope labels MUST include `"Hide LeetCode"` (or `"LeetCode: Hidden"`), and confirming MUST pass `requires_leetcode=false` to `POST /api/v1/jobs/dismiss-bulk`

### Requirement: Offline Mocked Verification for LeetCode Tag Workflows
Automated Vitest component tests and Playwright E2E smoke tests SHALL verify the `"LeetCode Interviews"` company switch, company/job `LeetCode` badges, `"Hide LeetCode"` filter toggle, `Clear` reset, and `Dismiss all` scope propagation offline using OpenAPI-typed mocked JSON fixtures.

#### Scenario: Vitest and Playwright pass offline for LeetCode tag features
- **WHEN** `make web-check` runs locally or in CI without a live backend
- **THEN** Vitest and Playwright MUST verify company modal toggling, company row badges, job row/inspector badges, `"Hide LeetCode"` filtering, and bulk-dismiss scoping with zero external network requests
