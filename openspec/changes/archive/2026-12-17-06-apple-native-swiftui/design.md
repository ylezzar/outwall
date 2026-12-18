# Design

## Context

Outwall's backend (`backend/`) and Web PWA (`web/`) are governed by a frozen OpenAPI 3.1 contract (`docs/openapi.json`). Slices 1–5 already provide ATS ingestion, regional salary-parity filtering, Stage-3 AI Flare scoring, Resume Tailoring Studio sessions, a DB-backed async scoring queue (`GET /api/v1/scoring/queue`, `POST /api/v1/scoring/score-all`), recurring expeditions (`GET/PUT /api/v1/schedule`), and server-side digest notifications (`webhook`, `ntfy`, `email`, plus `POST /api/v1/notifications/test`).

See `proposal.md` for motivation and the three `specs/*/spec.md` files for behavioral requirements. On macOS developer workstations without full Xcode installed (only Command Line Tools + Swift 6.3+), `swift build` and `swift test` run natively via SwiftPM, while XcodeGen (`apple/project.yml`) supports generating `Outwall.xcodeproj` for iOS Simulator and device builds.

## Goals / Non-Goals

**Goals:**
- Keep `docs/openapi.json`, `backend/`, and `web/` completely untouched while delivering a shared multiplatform SwiftUI client (`apple/`) targeting macOS 14+ and iOS 17+.
- Enforce Swift 6 strict concurrency (`Sendable`, actor-isolated networking, `@MainActor @Observable` state) with 100% offline testability via dependency-injected transports, secret stores, key-value stores, and notification center clients.
- Provide deterministic OpenAPI-to-Swift code generation with CI drift detection (`make apple-types-check`) and full offline verification (`make apple-check`).
- Partition all client-side state cleanly by `(serverURL, default_user_id)` so localhost, Tailscale, self-hosted VPS, and future multi-user logins stay isolated.

**Non-Goals:**
- Adding server-side APNs device-token registration endpoints (`POST /api/v1/devices/apns`) or `.p8` push relay services to `backend/`.
- Supporting watchOS, visionOS, Home Screen widgets, or offline queued write mutations.

## Decisions

### 1. Shared Ingestion vs. User-Scoped Data Boundary (Client Consumption & Local State)

Although Slice 6 introduces zero database migrations, the Apple client strictly respects Outwall's backend ownership boundary:

- **Shared Ingestion & Coordination Tables (read/triggered via API, shared catalog):**
  - `companies`: Listed via `GET /api/v1/companies` for Company filter pickers and Launch Expedition company selection.
  - `jobs`: Shared posting metadata (`id`, `company_id`, `external_id`, `title`, `location_raw`, `locations`, `team`, `url`, `posted_date`, `salary_min`, `salary_max`, `salary_currency`, `salary_raw`, `description_text`).
  - `expeditions`: Triggered via `POST /api/v1/expeditions` and inspected via `GET /api/v1/expeditions` for funnel telemetry (`raw_fetched`, `new_unseen`, `territory_matched`, `passed_pre_filter`, `salary_rejected`, `ready_for_flare`, `queued_for_scoring`, `errors`).
- **User-Scoped Tables (`user_id` FK -> `users.id`):**
  - `users` (`default_user_id` returned by `GET /health`), `territories` (`GET /api/v1/territories` for territory filter labels and floor lookup), `user_job_states` (`triage_status`, `flare`, `ai_score`, `landing_odds`, `salary_status`, `why_fit`, `main_gap`, `dealbreakers`, `resume_angle`, `best_archetype`, `notes`, `applied_tailor_session_id`), `scoring_queue_items` & `scoring_worker_state` (`GET /api/v1/scoring/queue`), `user_schedules` (`GET /api/v1/schedule`), and `tailor_sessions` (`tailored_resume_count` summary).
- **Client-Side Partitioning Key:**
  - `GET /health` returns `default_user_id` (currently `"local-default"`). Local persisted caches (`seenGreenFlareIDs`, last notification poll timestamp, last-used server profile) are keyed by `sha256(normalizedServerURL) + ":" + defaultUserId`. Switching servers or future authenticated users never leaks seen-ID state or triggers false notification storms.

### 2. Zero-Dependency Python OpenAPI 3.1 Swift Generator vs. Third-Party SPM Build Plugin

- **Decision:** Implement `apple/scripts/gen_openapi_swift.py` using Python 3.12 stdlib to generate:
  - `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPITypes.swift`
  - `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPIOperations.swift`
- **Rationale:**
  1. `docs/openapi.json` is OpenAPI `3.1.0` produced by FastAPI/Pydantic v2, which encodes nullable fields as `anyOf: [{type: ...}, {type: "null"}]`—requiring tailored Swift Optional (`T?`) mapping and custom `CodingKeys` (`snake_case` -> `camelCase`).
  2. External SPM build-tool plugins (such as `swift-openapi-generator`) pull transitive SwiftSyntax dependencies from GitHub during `swift test`, breaking offline sandboxed builds and increasing macOS CI cold-build times significantly.
  3. Mirrors `web/`'s `npm run check:types` workflow: `make apple-types` regenerates the two committed files and `make apple-types-check` runs `git diff --exit-code` on them.
- **Alternative Considered:** Hand-written `Codable` structs (rejected: violates single-source-of-truth contract invariant) or Apple's `swift-openapi-generator` (rejected: heavy transitive SwiftSyntax network dependency + OpenAPI 3.1 `anyOf` friction).

### 3. Modular Package Architecture (`apple/`)

```text
apple/
├── scripts/
│   └── gen_openapi_swift.py             # Deterministic OpenAPI 3.1 -> Swift 6 generator
├── project.yml                          # XcodeGen multiplatform spec (macOS 14+ / iOS 17+)
├── OutwallApp/
│   ├── OutwallApp.swift                 # @main App (WindowGroup + macOS MenuBarExtra + iOS BGAppRefresh)
│   ├── AppDelegate.swift                # UNUserNotificationCenterDelegate & APNs payload bridge
│   ├── Info.plist                       # outwall:// URL scheme, BGTaskSchedulerPermittedIdentifiers
│   └── OutwallApp.entitlements          # Keychain access, outgoing client, optional push
└── Packages/OutwallKit/
    ├── Package.swift                    # swift-tools-version: 6.0; macOS(.v14), iOS(.v17)
    ├── Sources/
    │   ├── OutwallAPI/
    │   │   ├── Generated/               # OpenAPITypes.swift, OpenAPIOperations.swift
    │   │   ├── HTTPTransport.swift      # HTTPTransport protocol + URLSessionTransport + MockHTTPTransport
    │   │   ├── OutwallAPIClient.swift   # Actor wrapping endpoints + ISO8601 fractional-second JSONDecoder
    │   │   └── OutwallAPIError.swift    # Structured HTTP (400/404/422/5xx), transport, & decoding errors
    │   ├── OutwallCore/
    │   │   ├── ServerConfigurationStore.swift  # URL validation/normalization, presets, Keychain SecretStore
    │   │   ├── FlareInboxViewModel.swift       # Buckets, filters, pagination, optimistic swipe + rollback
    │   │   ├── JobDetailViewModel.swift        # JD + gap loader, notes persistence
    │   │   ├── ExpeditionViewModel.swift       # Launch Expedition guard, funnel telemetry, sources & queue
    │   │   ├── TerritoriesViewModel.swift      # Territories CRUD + inline validation + bulk PUT
    │   │   ├── DossierViewModel.swift          # Dossier 404 onboarding, PUT/PATCH & YAML import
    │   │   ├── ScheduleViewModel.swift         # Recurring schedule GET/PUT + test notification
    │   │   ├── TailorResumeViewModel.swift     # 3-step Skill Check -> Generating -> PDF Review & Apply
    │   │   ├── GreenFlareNotificationCoordinator.swift # Baseline seed, dedupe, coalescing, actions
    │   │   ├── NtfyRemoteNotificationSubscriber.swift  # Optional self-hosted ntfy JSON/SSE listener
    │   │   ├── DeepLinkRouter.swift            # outwall://job/<id> + APNs userInfo["job_id"]
    │   │   └── SalaryFormatter.swift           # Floor comparison preserving "Salary unlisted"
    │   └── OutwallUI/
    │       ├── Theme/OutwallTheme.swift        # Slate Scout Regiment palette, FlareBadge, tabular metrics
    │       ├── Views/RootSplitView.swift       # Adaptive TabView (iOS compact) & NavigationSplitView (macOS/iPadOS)
    │       ├── Views/FlareListView.swift       # List, iOS swipeActions, filter bar, empty/error states
    │       ├── Views/JobDetailView.swift       # Split-pane inspector, symmetrical actions & Tailor Resume launch
    │       ├── Views/JobGapSheetView.swift     # Dedicated JD + Gap modal sheet
    │       ├── Views/LaunchExpeditionSheet.swift # Company picker, max_batch, funnel telemetry, queue bar
    │       ├── Views/ExpeditionsView.swift     # Full Expeditions history, source checks & company CRUD
    │       ├── Views/TerritoriesView.swift     # Territories & comp floor editor
    │       ├── Views/DossierView.swift         # Dossier editor, guardrails, Quick-Add & YAML importer
    │       ├── Views/TailorResumeSheet.swift   # 3-step Tailor Studio, PDFKit preview & ShareLink export
    │       ├── Views/PDFPreviewView.swift      # Multiplatform PDFKit PDFView wrapper
    │       ├── Views/MenuBarQuickCheckView.swift # macOS MenuBarExtra popover
    │       └── Views/ServerSettingsView.swift  # Server URL, Keychain token, schedule & notifications
    └── Tests/
        └── OutwallKitTests/                    # 100% offline Swift Testing / XCTest suite + JSON fixtures
```

- **Why keep UI and Core in `OutwallKit`:** `swift build` and `swift test` execute directly on macOS Command Line Tools without requiring full Xcode. Keeping `OutwallAPI`, `OutwallCore`, and `OutwallUI` inside a single SwiftPM package enables fast CI verification of all business logic, API decoding, and SwiftUI view compilation on any `macos-15` runner or local shell.

### 4. Configurable Server Connection (`localhost` / Tailscale / VPS) & Auth

- **URL Normalization & Validation (`ServerConfigurationStore`):**
  - Accepts `http://` or `https://`; trims whitespace and trailing `/`; rejects empty hosts, missing schemes, or non-HTTP schemes (e.g., `ftp://`).
  - **Cleartext Policy:** Permits `http://` without warning for `localhost`, `127.0.0.1`, `[::1]`, `*.local`, `*.ts.net` (Tailscale MagicDNS), and Tailscale CGNAT `100.64.0.0/10` (`100.64.x.x`–`100.127.x.x`). Displays an explicit non-blocking security warning banner when a non-local/non-Tailscale host uses `http://` instead of `https://`.
- **Reverse-Proxy Authentication:**
  - Outwall's backend runs without built-in auth on Day 1, but self-hosted VPS or Tailscale Funnel deployments commonly sit behind Caddy/Nginx/Tailscale bearer-token proxies. An optional `Authorization: Bearer <token>` header is stored exclusively in Apple Keychain via `SecretStore` (`KeychainSecretStore` in runtime, `InMemorySecretStore` in tests)—never in `UserDefaults`.
- **Connection Verification:**
  - `"Test Connection"` executes `GET /health` against the candidate URL + Keychain token and surfaces `status`, `database`, `default_user_id`, `worker_status`, and `scheduler_status`.

### 5. Multiplatform `NavigationSplitView`, iOS Swipe Actions & macOS Shortcuts / MenuBarExtra

- **Inbox Bucket Mapping:**
  - `Green Flares` -> `flare=green`, `triage_status=scored`
  - `Amber Flares` -> `flare=amber`, `triage_status=scored`
  - `Saved` -> `triage_status=saved`
  - `Applied` -> `triage_status=applied`
  - `Red Flares` -> `flare=red`
- **Adaptive Layout:**
  - Compact iOS (`horizontalSizeClass == .compact`): renders a native 5-tab `TabView` (`Flares`, `Expeditions`, `Territories`, `Dossier`, `Settings`) so every Scout HQ feature is reachable in one tap on iPhone, with a bucket switcher inside `Flares`.
  - macOS & iPadOS regular width: uses `NavigationSplitView` with Sidebar sections for **Flare Inbox** (`Green Flares`, `Amber Flares`, `Saved`, `Applied`, `Red Flares`) and **Command Center** (`Expeditions`, `Territories`, `Dossier`, `Settings`).
- **Symmetrical Job Detail Actions:**
  - `JobDetailView` renders a full-width primary `"Tailor Resume"` button, an equal-width 3-column grid for `Save`, `Applied`, and `Dismiss` with `.lineLimit(1)` and `.minimumScaleFactor(0.85)`, and an equal-width 2-column row for `JD + Gap` and `Open Posting` so buttons never wrap mid-word on narrow iPhones.
- **iOS Swipe Actions (`#if os(iOS)`):**
  - `.swipeActions(edge: .leading, allowsFullSwipe: true)`: `Save` (`triage_status="saved"`) and `Mark Applied` (`triage_status="applied"`).
  - `.swipeActions(edge: .trailing, allowsFullSwipe: true)`: `Dismiss` (`triage_status="dismissed"`).
  - Performs optimistic UI update immediately, sends `PATCH /api/v1/jobs/{id}/status`, and rolls back the exact prior row + selection state if the request fails.
- **macOS Keyboard Shortcuts & Focus Suppression (`#if os(macOS)`):**
  - Centralized `KeyboardShortcutHandler` evaluates keystrokes (`j`/`k`/`↓`/`↑`, `s`, `a`, `x`, `o`, `g`) only when `isTextInputFocused == false` (tracked via `@FocusState` on search/notes/settings fields and AppKit first-responder check for `NSTextView`).
  - Command-modified shortcuts (`⌘R` Refresh, `⌘⇧E` Launch Expedition, `⌘1`–`⌘4` switch bucket) remain wired via SwiftUI `Commands` / `.keyboardShortcut`.
- **macOS `MenuBarExtra` Quick-Check:**
  - Renders a compact geometric wing/flare icon with unread Green Flare count label; opens a `MenuBarQuickCheckView` popover showing live `ScoringQueueStatusResponse` summary, top 5 Green Flares (click to open in main window or quick-save), `"Refresh Now"`, `"Launch Expedition"`, and `"Open Scout HQ"`.
- **Adaptive Queue Polling:**
  - When `GET /api/v1/scoring/queue` indicates `status == "running"` or `"cooling_down"`, `ExpeditionViewModel` polls every 5–10 seconds and invalidates/reloads the active Flare inbox whenever `completed_in_run` increments; otherwise polls on foreground/menu-bar timer (default 5 minutes, user-configurable).

### 6. Local & Remote Green Flare Notification Pipeline

- **Local Polling & Baseline Seeding (`GreenFlareNotificationCoordinator`):**
  1. Queries `GET /api/v1/jobs?flare=green&triage_status=scored&limit=100`.
  2. Checks `SeenGreenFlareStore` under key `(normalizedServerURL, defaultUserId)`:
     - If no baseline exists yet for that key (`hasBaseline == false`), records all returned IDs as seen, sets `hasBaseline = true`, and schedules **0** notifications (prevents historical alert storms on first launch or server switch).
     - Otherwise, computes `newJobs = fetched.filter { !seenIDs.contains($0.id) }`.
  3. **Coalescing:**
     - `1...3` new jobs: schedules individual `UNNotificationRequest` items with `title = "Green Flare: \(job.title)"`, subtitle `company • aiScore`, body including territory + `SalaryFormatter.summary(...)`, `userInfo["job_id"] = job.id`, and category `"GREEN_FLARE_CATEGORY"` (`Save`, `Open Posting` actions).
     - `> 3` new jobs: schedules a single summary digest notification (`"\(newJobs.count) New Green Flares"`, listing top 2–3 companies/titles and deep-linking to the Green Flares bucket).
  4. **Atomic Commit:** Persists `seenIDs.union(newJobs.map(\.id))` **only after** `NotificationCenterClient.add(...)` returns without throwing.
- **iOS Background Refresh (`#if os(iOS)`):**
  - Registers `BGAppRefreshTask` (`com.outwall.app.refresh`), schedules next earliest fetch (`>= 15 min` per iOS `BGTaskScheduler`), runs `GreenFlareNotificationCoordinator.syncOnce()`, and properly calls `task.setTaskCompleted(success:)` + `expirationHandler` cancellation.
- **Remote Notifications & Optional Self-Hosted ntfy Listener:**
  - **APNs Bridge (`AppDelegate`):** Implements `UNUserNotificationCenterDelegate` to handle notification taps (`userInfo["job_id"]`) and quick action responses (`SAVE_JOB` -> `PATCH /api/v1/jobs/{id}/status`, `OPEN_POSTING` -> `NSWorkspace`/`UIApplication.open(url)`), plus `didReceiveRemoteNotification` payload parsing for future push relays (`aps` + `job_id`).
  - **Slice 5 Backend Integration:** `ServerSettingsView` reads `notification_channels` (`webhook_configured`, `ntfy_configured`, `email_configured`) from `GET /api/v1/schedule` and invokes `"Send Test Notification"` (`POST /api/v1/notifications/test`) without modifying backend `notified_at`.
  - **Optional Local ntfy Stream (`NtfyRemoteNotificationSubscriber`):** When the user supplies an ntfy JSON/SSE topic URL (`https://<ntfy-host>/<topic>/json` or `/sse`), listens asynchronously over an injectable stream transport, parses incoming alerts (extracting `job_id` / URL / message if present), and dispatches a native local notification without requiring any backend changes.

### 7. Failure Modes & Idempotency Guarantees

| Failure Mode | System Behavior & Recovery |
| --- | --- |
| Server unreachable / Tailscale disconnected / DNS failure | `OutwallAPIError.transport` surfaces an inline offline/connection banner with `"Retry"` and `"Server Settings"` link; existing cached inbox items remain visible; `seenGreenFlareIDs` is untouched. |
| HTTP `400` / `404` / `422` / `500` JSON | Decodes FastAPI `{"detail": ...}` (including Pydantic validation array details) into `OutwallAPIError.httpError(statusCode, detail)` and shows actionable message without crashing. |
| `PATCH /api/v1/jobs/{id}/status` fails after optimistic swipe | `FlareInboxViewModel` restores the pre-mutation item list and selection snapshot (`rollback`), surfaces error toast/banner; retrying `PATCH` is idempotent on the backend. |
| Rapid double-tap on `"Launch Expedition"` | `ExpeditionViewModel.isLaunching` actor/MainActor guard disables duplicate submission until `POST /api/v1/expeditions` resolves; partial ATS errors in `response.errors` are shown alongside funnel counts. |
| `UNUserNotificationCenter.add` throws or permission denied | `seenGreenFlareIDs` is **not** updated on scheduling error, guaranteeing the next sync retries delivery cleanly; denied permission displays a non-blocking Settings prompt rather than repeatedly throwing. |
| Server URL or user switches (`localhost` -> Tailscale) | `SeenGreenFlareStore` namespaces state by `(normalizedServerURL, defaultUserId)`; switching starts a fresh baseline without firing stale alerts. |
| Deep link arrives for a job not in the currently loaded page | `DeepLinkRouter` queries `GET /api/v1/jobs/{id}` directly and opens the inspector/JD+Gap sheet even if the job sits beyond page 1 or in another bucket. |

## Risks / Trade-offs

- **[Risk] iOS `BGAppRefreshTask` scheduling is opportunistic and throttled by iOS power management** → Mitigation: Document clearly in Settings, pair `BGAppRefreshTask` with foreground/launch refresh + optional self-hosted `ntfy` remote push (via Slice 5 `OUTWALL_NOTIFY_NTFY_URL` or in-app listener), and keep the extension point clean for a future APNs relay slice.
- **[Risk] SwiftPM `Package.swift` without `.xcodeproj` cannot directly launch an iOS Simulator app from CLI** → Mitigation: Provide `apple/project.yml` (XcodeGen) alongside SwiftPM `OutwallKit` so `swift build` / `swift test` run natively in Command Line Tools and CI `macos-15`, while developers with Xcode can run `xcodegen generate` for iOS Simulator and device signing.
- **[Risk] `docs/openapi.json` future additions could cause Swift client drift** → Mitigation: Enforce `make apple-types-check` in `Makefile` and GitHub Actions `apple-checks` (`macos-15`) alongside offline fixture contract tests in `OutwallKitTests`.
