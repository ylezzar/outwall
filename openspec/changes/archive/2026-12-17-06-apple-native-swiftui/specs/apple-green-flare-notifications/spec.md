# apple-green-flare-notifications Specification

## Purpose

Deliver timely, deduplicated local and remote notifications for newly scored Green Flares across macOS and iOS, preserving unlisted salary context, supporting deep-link navigation, and requiring zero backend API changes.

## ADDED Requirements

### Requirement: Local Green Flare Detection, Baseline Seeding, and Deduplication
The notification coordinator SHALL inspect `GET /api/v1/jobs?flare=green&triage_status=scored` on foreground refresh, macOS menu-bar polling, and iOS `BGAppRefreshTask`, seeding a baseline on first sync per `(serverURL, userId)` without alerting historical jobs and recording seen IDs atomically only after delivery succeeds.

#### Scenario: First sync or server switch seeds baseline without alert storm
- **WHEN** the app completes its first Green Flare sync for a `(serverURL, userId)` pair containing 15 existing Green Flares
- **THEN** all 15 IDs MUST be recorded as the baseline and zero local notifications MUST be scheduled

#### Scenario: Newly scored Green Flares fire once and retry cleanly if scheduling fails
- **WHEN** a subsequent sync detects `[jobA, jobB]` not present in the persisted seen-ID set
- **THEN** the coordinator MUST schedule notifications for `[jobA, jobB]` and persist their IDs only after scheduling succeeds; if scheduling throws an error, those IDs MUST remain unpersisted for the next sync retry

### Requirement: Notification Content, Batch Coalescing, and Quick Actions
Each Green Flare notification SHALL format title, company, AI score, matched territory, and salary vs. regional floor (preserving `"Salary unlisted"`), include `job_id` metadata and `Save`/`Open Posting` actions, and coalesce batches exceeding three jobs into a single digest summary.

#### Scenario: Small batches emit individual notifications while large batches coalesce
- **WHEN** 2 new Green Flares arrive in one poll vs. 6 new Green Flares arriving in one poll
- **THEN** 2 individual notifications (with `Save` and `Open Posting` actions and `userInfo["job_id"]`) MUST be scheduled for the 2-job batch, whereas exactly 1 summary digest notification MUST be scheduled for the 6-job batch

### Requirement: Remote Push Routing, Server Channel Visibility, and Optional ntfy Subscriber
The app SHALL handle APNs remote notification payloads and `outwall://job/<id>` deep links to focus the matching job in `NavigationSplitView`, surface Slice 5 server notification status (`GET /api/v1/schedule`) and `"Send Test Notification"` (`POST /api/v1/notifications/test`), and optionally subscribe to a user-configured ntfy topic stream.

#### Scenario: Deep-link URL or APNs userInfo navigates directly to the target job
- **WHEN** the app opens via `outwall://job/job-123` or receives a notification tap carrying `userInfo["job_id"] = "job-123"`
- **THEN** the router MUST select the job's bucket (or fetch `GET /api/v1/jobs/job-123`), highlight `job-123` in the split view, and open its inspector

#### Scenario: Settings inspects server notification channels and triggers test notification
- **WHEN** the user opens Notification Settings and triggers `"Send Test Notification"`
- **THEN** the app MUST display `webhook_configured`, `ntfy_configured`, and `email_configured` flags from `GET /api/v1/schedule` and render per-channel delivery results from `POST /api/v1/notifications/test`

#### Scenario: Optional ntfy JSON/SSE stream delivers instant remote Green Flare alerts offline-testably
- **WHEN** a user configures an optional ntfy topic URL in Settings and a mocked ntfy stream emits a JSON message referencing a Green Flare job
- **THEN** the subscriber MUST parse the alert payload and dispatch a local notification with deep-link metadata without blocking the UI
