# Tasks

## 1. OpenAPI Swift Codegen & SwiftPM Package Scaffold

- [x] 1.1 Implement `apple/scripts/gen_openapi_swift.py` using Python 3.12 stdlib to deterministically generate Swift 6 `Sendable` + `Codable` DTOs (`OpenAPITypes.swift`) and endpoint descriptors (`OpenAPIOperations.swift`) from frozen `docs/openapi.json` (preserving OpenAPI 3.1 `anyOf` nullability and `snake_case` -> `camelCase` `CodingKeys`), and run it to commit the initial generated files.
- [x] 1.2 Create `apple/Packages/OutwallKit/Package.swift` (`swift-tools-version: 6.0`, macOS 14+, iOS 17+) defining `OutwallAPI`, `OutwallCore`, `OutwallUI`, and `OutwallKitTests`, and update `.gitignore` for SwiftPM/Xcode generated artifacts (`apple/**/*.xcodeproj/`, `apple/**/*.xcuserdata/`).

## 2. Typed REST Client & Configurable Server Connection

- [x] 2.1 Implement `HTTPTransport`, `URLSessionTransport`, `MockHTTPTransport`, `OutwallAPIError` (decoding FastAPI `detail` strings and validation error arrays for `400`/`404`/`422`/`5xx`), ISO-8601 fractional-second date decoding, and the `OutwallAPIClient` actor covering `/health`, `/api/v1/jobs`, `/api/v1/jobs/{job_id}`, `/api/v1/jobs/{job_id}/status`, `/api/v1/expeditions`, `/api/v1/companies`, `/api/v1/territories`, `/api/v1/scoring/queue`, `/api/v1/scoring/score-all`, `/api/v1/scoring/queue/{pause,resume}`, `/api/v1/schedule`, and `/api/v1/notifications/test`.
- [x] 2.2 Implement `ServerConfigurationStore` (presets and validation/normalization for `localhost`, Tailscale MagicDNS/CGNAT `100.64.0.0/10`, and HTTPS VPS URLs; non-local cleartext warning), `SecretStore` protocol + `KeychainSecretStore` for optional reverse-proxy bearer tokens, and `"Test Connection"` via `GET /health`.

## 3. Core ViewModels, Salary Formatting & Notification Pipeline

- [ ] 3.1 Implement `SalaryFormatter` (explicitly preserving `"Salary unlisted"` vs. regional `min_base_floor`), `FlareInboxViewModel` (bucket query mapping for Green/Amber/Saved/Applied/Red, Territory/Company/Salary Status/debounced search filters, pagination reset, and optimistic triage update + rollback), `JobDetailViewModel` (JD + gap loading and notes save), and `ExpeditionViewModel` (duplicate-launch guard, funnel telemetry state, adaptive queue polling, `"Score All Pending"`, pause/resume).
- [ ] 3.2 Implement `GreenFlareNotificationCoordinator` (injectable `NotificationCenterClient` and `SeenGreenFlareStore` partitioned by `(serverURL, defaultUserId)`, baseline seeding on first sync, atomic seen-ID commit after delivery succeeds, `<= 3` individual vs. `> 3` summary coalescing, `Save`/`Open Posting` actions), `DeepLinkRouter` (`outwall://job/<id>` and APNs `userInfo["job_id"]`), and optional `NtfyRemoteNotificationSubscriber` over an injectable stream transport.

## 4. Shared Multiplatform SwiftUI Views & Platform Integrations

- [ ] 4.1 Implement Slate Scout Regiment theme tokens (`OutwallTheme.swift` with Emerald/Amber/Crimson flare badges and `.monospacedDigit()` metrics), `RootSplitView` (`NavigationSplitView` sidebar + searchable inbox + filter bar), `FlareListView`, and `FlareRowView`.
- [ ] 4.2 Implement `JobDetailView` and `JobGapSheetView` (`GET /api/v1/jobs/{id}` full JD, salary vs. floor card preserving `unlisted`, `Why Fit`, `Main Gap`, `Dealbreakers`, `Tailor Angle`, `best_archetype`, matched keywords, external ATS link, and editable notes persisted via `PATCH /api/v1/jobs/{id}/status`), plus `LaunchExpeditionSheet` (company subset picker, `max_batch`, `auto_score`, funnel telemetry card, and `ScoringQueueBannerView`).
- [ ] 4.3 Add `#if os(iOS)` row swipe actions (`Save`, `Mark Applied`, `Dismiss`) and `BGAppRefreshTask` (`com.outwall.app.refresh`) scheduling, plus `#if os(macOS)` keyboard shortcuts (`j`/`k`/`↓`/`↑`, `s`, `a`, `x`, `o`, `g`, `⌘R`, `⌘⇧E`, `⌘1`–`⌘4` with text-input focus suppression) and `MenuBarExtra` (`MenuBarQuickCheckView`).
- [ ] 4.4 Implement `ServerSettingsView` (server URL presets & validation, Keychain token input, `"Test Connection"`, notification permission & polling interval controls, Slice 5 `notification_channels` status from `GET /api/v1/schedule`, `"Send Test Notification"`, optional ntfy topic URL) and `apple/OutwallApp/` (`OutwallApp.swift`, `AppDelegate.swift`, `Info.plist`, `OutwallApp.entitlements`, `apple/project.yml`).

## 5. Offline Fixture Tests (`OutwallKitTests`)

- [ ] 5.1 Add recorded JSON fixture contract tests verifying OpenAPI 3.1 decoding (including `null` `anyOf` fields and fractional ISO-8601 timestamps) and `OutwallAPIClient` + `OutwallAPIError` behavior across all endpoints over `MockHTTPTransport` with zero live network calls.
- [ ] 5.2 Add unit tests for `ServerConfigurationStore` (`localhost` / Tailscale / VPS validation, cleartext warnings, Keychain secret isolation), `SalaryFormatter` (`unlisted` preservation), `FlareInboxViewModel` (bucket query mapping, filter resets, optimistic swipe rollback), macOS shortcut focus-suppression gating, and `ExpeditionViewModel` (funnel telemetry and duplicate-submit guard).
- [ ] 5.3 Add unit tests for `GreenFlareNotificationCoordinator` (baseline suppression, deduplication, atomic failure retry, `<= 3` vs. `> 3` coalescing, server-switch baseline reset), `DeepLinkRouter`, and `NtfyRemoteNotificationSubscriber` over mocked transports.

## 6. Makefile, CI Integration & Verification

- [ ] 6.1 Add `apple-types`, `apple-types-check`, `apple-test`, `apple-build`, and `apple-check` targets to `Makefile`, and wire a new `apple-checks` job (`runs-on: macos-15`) executing `make apple-check` into `.github/workflows/ci.yml` so all new SwiftPM tests and OpenAPI drift checks run automatically in CI.
- [ ] 6.2 Run `make apple-check`, `make check`, and `make web-check` locally to verify zero OpenAPI drift, zero modifications to `docs/openapi.json` / `backend/` / `web/`, and 100% passing offline test suites.
