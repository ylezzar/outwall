# Spec Delta

## ADDED Requirements

### Requirement: Native Flare Inbox LeetCode Badges and Hide LeetCode Filter
The native macOS and iOS Flare Inbox SHALL display a violet `LeetCode` capsule badge in `FlareRowView` and `JobDetailView` when `job.requiresLeetcode` is `true` (omitting it when `false`), and SHALL provide a `"Hide LeetCode"` filter toggle chip in `FlareListView` backed by `FlareInboxViewModel`.

#### Scenario: Flare rows and detail header show violet LeetCode badge only when flagged
- **WHEN** a job decoded from `GET /api/v1/jobs` or `GET /api/v1/jobs/{id}` has `requiresLeetcode == true` versus `false`
- **THEN** `FlareRowView` and `JobDetailView` MUST render a violet `LeetCode` badge for `true` and omit the badge for `false`

#### Scenario: Hide LeetCode filter chip toggles query parameter, pagination reset, and Clear state
- **WHEN** the user taps the `"Hide LeetCode"` filter chip in `FlareListView` (or calls `applyFilters(hideLeetcode: true)` on `FlareInboxViewModel`), then triggers `Clear`
- **THEN** activating the chip MUST set `hideLeetcode == true`, include `hideLeetcode` in `hasActiveFilters`, reset `offset` to `0`, and query `GET /api/v1/jobs` with `requires_leetcode=false`; clearing filters MUST reset `hideLeetcode` to `false` and omit `requires_leetcode` from subsequent requests, verified offline in Swift Testing
