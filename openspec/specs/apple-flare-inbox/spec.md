# apple-flare-inbox Specification

## Purpose

Deliver a shared multiplatform SwiftUI Scout HQ command center for macOS 14+ and iOS 17+ featuring a `NavigationSplitView` Flare inbox, iOS swipe triage, macOS keyboard shortcuts and menu-bar quick-check, JD + gap inspection, and one-click Expedition launching.

## Requirements

### Requirement: Multiplatform NavigationSplitView Flare Inbox and Filters
The SwiftUI app SHALL present a `NavigationSplitView` Flare inbox with primary destinations **Green Flares**, **Amber Flares**, **Saved**, and **Applied** (plus secondary access to **Red Flares**), supporting Territory, Company, Salary Status, and debounced Search filters while preserving `unlisted` salaries.

#### Scenario: Inbox buckets map deterministically to GET /api/v1/jobs parameters
- **WHEN** the user selects an inbox bucket in the `NavigationSplitView` sidebar
- **THEN** the client MUST query `GET /api/v1/jobs` with:
  - **Green Flares**: `flare=green` and `triage_status=scored`
  - **Amber Flares**: `flare=amber` and `triage_status=scored`
  - **Saved**: `triage_status=saved`
  - **Applied**: `triage_status=applied`
  - **Red Flares**: `flare=red`

#### Scenario: Filters narrow results, reset pagination, and preserve unlisted salaries
- **WHEN** the user applies Territory, Company, Salary Status (`meets_floor`, `straddles_floor`, `unlisted`, `below_floor`), or search filters
- **THEN** the client MUST pass `territory_id`, `company_id`, `salary_status`, and `search` to `GET /api/v1/jobs`, reset `offset` to `0`, and render `"Salary unlisted"` visibly without hiding or auto-rejecting `unlisted` roles

### Requirement: iOS Swipe Triage Actions with Optimistic Rollback
On iOS, Flare inbox rows SHALL support native swipe actions (`Save` and `Mark Applied` on leading swipe; `Dismiss` on trailing swipe) that update `triage_status` via `PATCH /api/v1/jobs/{id}/status` with optimistic list feedback and rollback on failure.

#### Scenario: Leading and trailing swipes persist triage status updates
- **WHEN** an iOS user triggers `Save` (`triage_status="saved"`), `Mark Applied` (`triage_status="applied"`), or `Dismiss` (`triage_status="dismissed"`) on a job row
- **THEN** the app MUST optimistically update the row out of scored inbox buckets and send `PATCH /api/v1/jobs/{id}/status` with the selected `triage_status`

#### Scenario: Failed triage mutation rolls back optimistic state
- **WHEN** `PATCH /api/v1/jobs/{id}/status` fails with an HTTP error or transport timeout
- **THEN** the app MUST restore the job row to its prior inbox state and display a non-blocking error message allowing retry

### Requirement: macOS Keyboard Shortcuts and Menu-Bar Quick-Check
On macOS, the app SHALL provide keyboard shortcuts for rapid triage (`j`/`k` or `↓`/`↑` navigate, `s` save, `a` applied, `x` dismiss, `o` open ATS posting, `g` open JD + Gap sheet, `⌘R` refresh, `⌘⇧E` launch expedition, `⌘1`–`⌘4` switch bucket) and a `MenuBarExtra` quick-check popover.

#### Scenario: Single-key triage shortcuts are suppressed during text input
- **WHEN** keyboard focus is inside a search field, notes editor, or server configuration text field
- **THEN** single-key shortcuts (`j`, `k`, `s`, `a`, `x`, `o`, `g`) MUST NOT trigger navigation or triage mutations, while working immediately when focus returns to the Flare list

#### Scenario: MenuBarExtra quick-check shows live counts, worker state, and actions
- **WHEN** the user opens the macOS menu-bar popover
- **THEN** it MUST show the current unseen Green Flare count, live scoring worker status (`idle`/`running`/`cooling_down`/`paused`), top Green Flares with quick open/triage actions, `"Refresh Now"`, `"Launch Expedition"`, and `"Open Scout HQ"`

### Requirement: JD + Gap Sheet and Split-Pane Inspector
Selecting a job or opening the JD + Gap sheet SHALL fetch `GET /api/v1/jobs/{id}` and display salary vs. regional floor (`min_base_floor` / `floor_currency`), `Why Fit`, `Main Gap`, `Dealbreakers`, `Tailor Angle`, `best_archetype`, full `description_text`, ATS link, and editable notes.

#### Scenario: Job detail and gap sheet surface Stage-3 evaluation and unlisted salary context
- **WHEN** the user selects a job or triggers the JD + Gap sheet (`g` on macOS or toolbar button on iOS/macOS)
- **THEN** the client MUST call `GET /api/v1/jobs/{id}` and display salary vs. regional floor (explicitly showing `"Salary unlisted"` when `salary_status == "unlisted"`), `why_fit`, `main_gap`, `dealbreakers`, `resume_angle`, `best_archetype`, `matched_keywords`, `tailored_resume_count`, and full `description_text`

#### Scenario: Editing notes persists via PATCH /api/v1/jobs/{id}/status
- **WHEN** the user edits job notes in the inspector or JD + Gap sheet and saves
- **THEN** the client MUST send `PATCH /api/v1/jobs/{id}/status` with the updated `notes` string without overwriting `triage_status`

#### Scenario: Job detail renders symmetrical single-line action buttons and Tailor Resume launch
- **WHEN** a job is opened in the inspector on compact iOS or macOS viewports
- **THEN** the action controls MUST render a full-width primary `"Tailor Resume"` action plus equal-width, single-line triage buttons (`Save`, `Applied`, `Dismiss`) and secondary controls (`JD + Gap`, `Open Posting`) without wrapping labels onto multiple lines

#### Scenario: Compact iOS renders 5-tab navigation while macOS and iPadOS render split-view sidebar
- **WHEN** the app renders in compact horizontal size class on iPhone vs. regular width on macOS or iPadOS
- **THEN** compact iOS MUST present bottom tabs for `Flares`, `Expeditions`, `Territories`, `Dossier`, and `Settings`, while regular width presents `NavigationSplitView` sidebar sections for `Flare Inbox` and `Command Center`

### Requirement: Launch Expedition Action and Live Queue Telemetry
The app SHALL provide a `"Launch Expedition"` sheet/command allowing selection of all enabled companies or a subset (`GET /api/v1/companies`), `max_batch`, and `auto_score`, calling `POST /api/v1/expeditions`, rendering funnel telemetry, and surfacing live scoring queue controls.

#### Scenario: Launching an expedition renders funnel counts and prevents duplicate submits
- **WHEN** the user triggers `"Launch Expedition"` with chosen `company_ids`, `max_batch`, and `auto_score`
- **THEN** the UI MUST disable duplicate submission while in flight, call `POST /api/v1/expeditions`, display `raw_fetched`, `new_unseen`, `territory_matched`, `passed_pre_filter`, `salary_rejected`, `ready_for_flare`, `queued_for_scoring`, and per-company `errors`, and refresh both the Flare inbox and `GET /api/v1/scoring/queue`

#### Scenario: Live scoring queue banner supports Score All Pending, pause, and resume
- **WHEN** `GET /api/v1/scoring/queue` reports `pending_flare_backlog > 0` or active worker progress
- **THEN** the app MUST display queue counts and worker status (`active_provider`, `active_model`, `cooldown_until`) and provide `"Score All Pending"` (`POST /api/v1/scoring/score-all`), `"Pause"` (`POST /api/v1/scoring/queue/pause`), and `"Resume"` (`POST /api/v1/scoring/queue/resume`) actions

### Requirement: Native Flare Inbox LeetCode Badges and Hide LeetCode Filter
The native macOS and iOS Flare Inbox SHALL display a violet `LeetCode` capsule badge in `FlareRowView` and `JobDetailView` when `job.requiresLeetcode` is `true` (omitting it when `false`), and SHALL provide a `"Hide LeetCode"` filter toggle chip in `FlareListView` backed by `FlareInboxViewModel`.

#### Scenario: Flare rows and detail header show violet LeetCode badge only when flagged
- **WHEN** a job decoded from `GET /api/v1/jobs` or `GET /api/v1/jobs/{id}` has `requiresLeetcode == true` versus `false`
- **THEN** `FlareRowView` and `JobDetailView` MUST render a violet `LeetCode` badge for `true` and omit the badge for `false`

#### Scenario: Hide LeetCode filter chip toggles query parameter, pagination reset, and Clear state
- **WHEN** the user taps the `"Hide LeetCode"` filter chip in `FlareListView` (or calls `applyFilters(hideLeetcode: true)` on `FlareInboxViewModel`), then triggers `Clear`
- **THEN** activating the chip MUST set `hideLeetcode == true`, include `hideLeetcode` in `hasActiveFilters`, reset `offset` to `0`, and query `GET /api/v1/jobs` with `requires_leetcode=false`; clearing filters MUST reset `hideLeetcode` to `false` and omit `requires_leetcode` from subsequent requests, verified offline in Swift Testing
