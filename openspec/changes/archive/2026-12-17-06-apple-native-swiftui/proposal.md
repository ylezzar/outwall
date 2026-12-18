# Proposal

## Why

Slices 1–5 deliver ATS ingestion, regional salary-parity filtering, AI Flare scoring, the Dossier-grounded Resume Tailoring Studio, the async background scoring queue, recurring scheduled expeditions, digest notifications, and the Scout HQ Web PWA—all anchored to Outwall's frozen OpenAPI 3.1 contract (`docs/openapi.json`). Building **Slice 6 (`06-apple-native-swiftui`)** delivers Outwall's Phase 2 native multiplatform SwiftUI client under `apple/` targeting macOS 14+ and iOS 17+, unlocking native iOS swipe triage, macOS keyboard-first shortcuts and menu-bar quick-checks, focused JD + gap review, one-click Expedition launching, and local/remote Green Flare notifications against any reachable Outwall server (`localhost`, Tailscale, or self-hosted VPS).

## What Changes

Introduce **Slice 6 (`06-apple-native-swiftui`)** — a shared multiplatform macOS and iOS SwiftUI application and SwiftPM SDK under `apple/`, wired directly to the frozen `docs/openapi.json` OpenAPI 3.1 specification with zero backend changes.

**In Scope:**
- **Frozen OpenAPI 3.1 Swift Client Layer (`apple/Packages/OutwallKit` — `OutwallAPI` + `OutwallCore`):**
  - Keep `docs/openapi.json` and `backend/` strictly frozen with zero server changes.
  - Provide a deterministic Swift contract generator (`apple/scripts/gen_openapi_swift.py`) producing Swift 6 `Sendable` + `Codable` DTOs and endpoint descriptors (`OpenAPITypes.swift`, `OpenAPIOperations.swift`) from `docs/openapi.json`, paired with a byte-for-byte drift verification check (`make apple-types-check`).
  - Provide a protocol-backed `HTTPTransport` (`URLSessionTransport` for runtime, `MockHTTPTransport` for offline tests) and typed `OutwallAPIClient` actor supporting configurable server URLs (`localhost`, Tailscale MagicDNS/CGNAT IP, self-hosted HTTPS VPS), URL validation/normalization, Keychain-backed optional reverse-proxy bearer tokens (`SecretStore`), `GET /health` verification, and structured `OutwallAPIError` mapping.
- **Shared Multiplatform SwiftUI App (`apple/OutwallApp` + `OutwallUI`, macOS 14+ & iOS 17+):**
  - Adaptive navigation: native 5-tab `TabView` (`Flares`, `Expeditions`, `Territories`, `Dossier`, `Settings`) on compact iOS viewports and `NavigationSplitView` (`Flare Inbox` + `Command Center`) on macOS and iPadOS.
  - Flare Inbox with primary triage buckets **Green Flares** (`flare=green&triage_status=scored`), **Amber Flares** (`flare=amber&triage_status=scored`), **Saved** (`triage_status=saved`), and **Applied** (`triage_status=applied`), secondary access to **Red Flares** (`flare=red`), native `.searchable(...)`, and filters for Territory, Company, and Salary Status (`meets_floor`, `straddles_floor`, `unlisted`, `below_floor`).
  - Dark-first Slate Scout Regiment styling adapted for native macOS and iOS ergonomics (Emerald/Amber/Crimson flare badges, `.monospacedDigit()` tabular readouts, symmetrical single-line Job Detail action buttons, and explicit preservation of `unlisted` salaries).
  - **iOS Swipe Actions**: Leading swipe actions (`Save`, `Mark Applied`) and trailing swipe action (`Dismiss`) invoking `PATCH /api/v1/jobs/{id}/status` with optimistic list updates and deterministic rollback on failure.
  - **macOS Keyboard Shortcuts & Menu-Bar Quick-Check**: Keyboard triage (`j`/`k` or `↓`/`↑`, `s` save, `a` applied, `x` dismiss, `o` open ATS posting, `g` open JD + Gap sheet, `⌘R` refresh, `⌘⇧E` launch expedition, `⌘1`–`⌘4` switch inbox bucket) suppressed when focus resides in text inputs; `MenuBarExtra` popover displaying unread Green Flare count, live scoring worker status, top Green Flares with quick open/triage, and `"Launch Expedition"`.
  - **JD + Gap Sheet (`JobGapSheetView` & split-pane inspector)**: Fetches `GET /api/v1/jobs/{id}` and renders salary vs. regional floor (`min_base_floor` / `floor_currency`, preserving `"Salary unlisted"`), `Why Fit`, `Main Gap`, `Dealbreakers`, `Tailor Angle` (`resume_angle`), `best_archetype`, matched keywords, full `description_text`, external ATS link, `"Tailor Resume"` launch action, and editable `notes` saved via `PATCH /api/v1/jobs/{id}/status`.
  - **Full Scout HQ Command Center Parity (`ExpeditionsView`, `TerritoriesView`, `DossierView`, `TailorResumeSheet`, `ServerSettingsView`):**
    - **Expeditions & Sources:** Launch Expedition (`POST /api/v1/expeditions`), funnel telemetry (`raw_fetched` -> `ready_for_flare`), run history with `"Score Pending"` (`POST /api/v1/expeditions/{id}/score`), live queue telemetry (`Score All`, `Pause`, `Resume`, `Retry Failed`), and Company source management (`POST /api/v1/companies/check`, enable/disable toggles, Add/Delete Company).
    - **Territories & Comp Floors:** Edit, add, and delete target regions and minimum base salary floors via `GET`/`PUT /api/v1/territories`.
    - **Dossier:** 404 onboarding state, full profile/archetypes/skills/experience/education/publications/verified facts/`non_experience_guardrails` (`do_not_claim`) editor (`PUT /api/v1/dossier`), Quick-Add (`PATCH /api/v1/dossier`), and YAML import (`POST /api/v1/dossier/import-yaml`) via text paste or `.fileImporter`.
    - **Recurring Schedule & Notifications:** Full `GET`/`PUT /api/v1/schedule` cron/IANA timezone/company/threshold editor alongside Server Connection and `"Send Test Notification"`.
    - **Resume Tailoring Studio:** 3-step grounded workflow (`Skill Check` 0–5 gap questions -> `Generating` -> `Review & Apply` with native `PDFKit` preview, `ShareLink` PDF export, interview talking points, session history, and `"Mark Applied with This Resume"`).
- **Local & Remote Notifications for New Green Flares:**
  - Native `UNUserNotificationCenter` local notifications triggered by foreground refresh, macOS menu-bar periodic polling, and iOS `BGAppRefreshTask`, using per-`(serverURL, userId)` baseline seeding (no historical alert flood), persisted seen-ID deduplication, atomic failure safety, batch coalescing (`<= 3` individual vs. `> 3` digest summary), salary-vs-floor summaries, notification quick actions (`Save`, `Open Posting`), and deep-link routing (`outwall://job/<id>` / `userInfo["job_id"]`).
  - Remote notification plumbing compatible with frozen `docs/openapi.json`: APNs delegate and deep-link payload handler, Settings visibility into Slice 5 backend notification channels (`GET /api/v1/schedule`) + `"Send Test Notification"` (`POST /api/v1/notifications/test`), and an optional local-only **ntfy JSON/SSE subscriber** translating remote self-hosted alerts into native notifications over Tailscale/VPS.
- **Offline Fixture Testing, Makefile & CI:**
  - 100% offline SwiftPM test suite (`OutwallKitTests`) exercising OpenAPI contract decoding, URL/Keychain config, inbox triage/filter/rollback, shortcut gating, expedition telemetry, notification deduplication/coalescing/deep-links, and ntfy parsing using recorded JSON fixtures (zero live network calls).
  - `Makefile` targets (`apple-types`, `apple-types-check`, `apple-test`, `apple-build`, `apple-check`) and `.github/workflows/ci.yml` `apple-checks` job (`macos-15`).

**Out of Scope:**
- Any backend API, database schema, or `docs/openapi.json` changes (including server-side APNs device-token registration endpoints `POST /api/v1/devices/apns` and `.p8` APNs push relay — deferred to a future push-relay slice).
- watchOS / visionOS targets, Home Screen Widgets, App Store / TestFlight distribution signing, and offline write-mutation sync queues.

## Capabilities

### New Capabilities
- `apple-openapi-client`: Deterministic Swift 6 OpenAPI 3.1 contract codegen, drift verification, typed async REST client, and configurable server/Keychain connection store for localhost, Tailscale, and VPS targets.
- `apple-flare-inbox`: Shared macOS and iOS adaptive Flare inbox (`TabView` on compact iOS, `NavigationSplitView` on macOS/iPadOS) with iOS swipe triage, macOS keyboard shortcuts and menu-bar quick-check, symmetrical Job Detail actions, JD + gap sheet, and Launch Expedition workflow.
- `apple-green-flare-notifications`: Local Green Flare alert detection with baseline seeding, deduplication, coalescing, `BGAppRefreshTask`/menu-bar polling, APNs/deep-link routing, backend test-notification status, and optional self-hosted ntfy listener.
- `apple-scout-hq-parity`: Native macOS and iOS Expeditions & Company Sources management, Territories & Comp Floors editor, Dossier & YAML import editor, Recurring Schedule configuration, and 3-step Resume Tailoring Studio with `PDFKit` preview and share export.

### Modified Capabilities
<!-- None: docs/openapi.json and all backend/web capabilities remain unchanged. -->

## Impact

- **New directory (`apple/`):** `apple/scripts/gen_openapi_swift.py`, `apple/Packages/OutwallKit/` (`OutwallAPI`, `OutwallCore`, `OutwallUI`, `OutwallKitTests`), `apple/OutwallApp/` (multiplatform app entry point, `Info.plist`, entitlements), and `apple/project.yml` (XcodeGen definition).
- **Contract & Backend:** Strictly zero modifications to `docs/openapi.json`, `backend/`, or `web/`.
- **Tooling & CI:** New `apple-*` targets in `Makefile`, new `apple-checks` job on `macos-15` in `.github/workflows/ci.yml`, and SwiftPM/Xcode build artifact ignores in `.gitignore` (`*.xcodeproj` / `*.xcuserdata` if generated).
