# Tasks

## 1. Schema, Migration & Seed

- [x] 1.1 Add `requires_leetcode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())` to `Company` in `backend/src/outwall/models.py`.
- [x] 1.2 Create Alembic migration `backend/alembic/versions/0010_company_requires_leetcode.py` revising `0009_jobs_posted_at`: add non-null `requires_leetcode` (server default `false`) via `op.batch_alter_table("companies")` guarded by `inspector.get_columns("companies")`, run a one-time `UPDATE companies SET requires_leetcode = true WHERE id IN (...)` for the 22 researched Tier 1 + Tier 2 IDs (`amazon`, `apple`, `databricks`, `google`, `meta`, `microsoft`, `oracle`, `snap`, `uber`, `arista`, `broadcom`, `cisco`, `crowdstrike`, `datadog`, `fortinet`, `netskope`, `nvidia`, `paloaltonetworks`, `purestorage`, `qualcomm`, `samsung`, `zscaler`) only when the column is first added, and implement guarded `downgrade()`.
- [x] 1.3 Update `backend/seed/defaults.json` to set `"requires_leetcode": true` on all 22 Tier 1 + Tier 2 company entries (including `meta`) and `"requires_leetcode": false` on the remaining 40 entries (62 total).
- [x] 1.4 Update `seed_defaults()` in `backend/src/outwall/seed.py` to pass `requires_leetcode=bool(comp.get("requires_leetcode", False))` when inserting missing companies without overwriting existing rows.

## 2. Backend Schemas & API

- [x] 2.1 Add `requires_leetcode` to `CompanyCreate` (default `False`), `CompanyUpdate` (default `None`), `CompanyResponse` (`bool`), and `JobSummaryResponse` (default `False`, inherited by `JobDetailResponse`) in `backend/src/outwall/schemas.py`, leaving `PendingBatchJobItem` unchanged.
- [x] 2.2 Pass `requires_leetcode=payload.requires_leetcode` in `create_company` inside `backend/src/outwall/api/routes_companies.py` (confirm `update_company` updates it via `model_dump(exclude_unset=True)`).
- [x] 2.3 Update `backend/src/outwall/api/routes_jobs.py` to join `Company` in `list_jobs`, `get_job`, and `dismiss_bulk_jobs`, pass `company.requires_leetcode` through `_to_summary` / `_to_detail` (including `patch_job_status` response serialization via `job.company.requires_leetcode`), add `requires_leetcode: bool | None = Query(default=None)` filtering to `_apply_job_filters`, `list_jobs`, and `dismiss_bulk_jobs`, and include `requires_leetcode` in `dismiss_bulk_jobs`'s `effective_filters` check. Confirm `get_pending_batch` and Stage-2/Stage-3 scoring code remain completely untouched.

## 3. OpenAPI & Multi-Client Codegen

- [x] 3.1 Run `make openapi` to regenerate `docs/openapi.json` and confirm `requires_leetcode` appears on company schemas, job summary/detail schemas, `GET /api/v1/jobs`, and `POST /api/v1/jobs/dismiss-bulk`.
- [x] 3.2 Run `make web-types` to regenerate `web/src/api/generated.ts` and update `web/src/api/types.ts` / `web/src/api/client.ts` only if explicit query parameter forwarding or aliases are needed.
- [x] 3.3 Run `make apple-types` to regenerate Swift 6 OpenAPI DTOs under `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/` and verify `requiresLeetcode` is generated on `CompanyCreate`, `CompanyUpdate`, `CompanyResponse`, `JobSummaryResponse`, and `JobDetailResponse`.

## 4. Web Scout HQ UI

- [x] 4.1 Update `web/src/features/companies/CompanyFormModal.tsx` to include a `"LeetCode Interviews"` switch (`role="switch"`) alongside `Broad Portal` and `Enabled`, wired to both create and edit payloads.
- [x] 4.2 Update `web/src/features/companies/CompanySourcesSection.tsx` to display a violet `LeetCode` badge on rows where `company.requires_leetcode` is `true`, and invalidate `["jobs"]` queries alongside `["companies"]` when creating or updating a company so job badges and active filters update immediately.
- [x] 4.3 Update `web/src/features/flare-feed/JobListItem.tsx` and `web/src/features/flare-feed/JobInspector.tsx` to render a violet `LeetCode` badge when `job.requires_leetcode` is `true` (omitted when `false`).
- [x] 4.4 Update `web/src/features/flare-feed/FlareFeedPage.tsx` to add a `"Hide LeetCode"` toggle button (`aria-pressed`) in the filter bar that passes `requires_leetcode: false` to `useJobs` and `useBulkDismissJobs`, resets `offset` to `0`, is included in `hasFilters` / `clearFilters()`, and adds `"LeetCode: Hidden"` to `activeFilterLabels` for `DismissAllDialog`.

## 5. Apple SwiftUI Client

- [x] 5.1 Add `requiresLeetcode: Bool? = nil` to `JobListQuery` and encode `requires_leetcode=true|false` in `OutwallAPIClient.listJobs` (`apple/Packages/OutwallKit/Sources/OutwallAPI/OutwallAPIClient.swift`).
- [x] 5.2 Add `requiresLeetcode: Bool? = nil` to `FlareInboxBucket.makeQuery` (`apple/Packages/OutwallKit/Sources/OutwallCore/InboxModels.swift`).
- [x] 5.3 Update `FlareInboxViewModel` (`apple/Packages/OutwallKit/Sources/OutwallCore/FlareInboxViewModel.swift`) with `hideLeetcode: Bool = false`, wired into `hasActiveFilters`, `applyFilters(hideLeetcode:)`, `clearFilters()`, and `makeQuery(requiresLeetcode: hideLeetcode ? false : nil)`.
- [x] 5.4 Add `OutwallTheme.violet` and `LeetCodeBadgeView` in `apple/Packages/OutwallKit/Sources/OutwallUI/Theme/OutwallTheme.swift`.
- [x] 5.5 Update `FlareListView.swift` to add a `"Hide LeetCode"` filter chip in `filterBar`, and update `FlareRowView.swift` and `JobDetailView.swift` to render `LeetCodeBadgeView()` when `job.requiresLeetcode` is `true`.
- [x] 5.6 Add `toggleCompanyRequiresLeetcode(_ company: CompanyResponse)` to `ExpeditionViewModel.swift` (`PATCH /api/v1/companies/{id}`, invoking `onCompaniesChanged` on success without mutating on failure), verify `onCompaniesChanged` refreshes inbox jobs in `AppEnvironment.swift`, and update `ExpeditionsView.swift` to render `LeetCodeBadgeView()` on tagged rows, add a context-menu toggle action, and add `Toggle("LeetCode Interviews", isOn: $requiresLeetcode)` in `AddCompanySheet`.

## 6. Offline Tests & CI Verification

- [x] 6.1 Add offline backend tests in `backend/tests/test_schema_and_seed.py` and `backend/tests/test_api_integration.py` covering: migration `0010` upgrade/backfill/idempotency/downgrade (including absent-ID safety), `seed_defaults` pre-tagging (22 true / 40 false) without overwriting manual edits, company CRUD `requires_leetcode` persistence, job summary/detail/status-patch exposure reflecting live company toggles, `GET /api/v1/jobs?requires_leetcode=true|false|invalid`, `POST /api/v1/jobs/dismiss-bulk?requires_leetcode=false|invalid` (including valid-scope acceptance without extra filters), and scoring/pending-batch isolation.
- [x] 6.2 Add offline Web unit/component tests in `web/src/features/companies/CompanyManagement.test.tsx`, `web/src/features/flare-feed/FlareFeedPage.test.tsx`, and `web/e2e/smoke.spec.ts` covering the `"LeetCode Interviews"` switch, company/job/inspector violet `LeetCode` badges, `"Hide LeetCode"` filter toggle, `Clear` reset, and `Dismiss all` scope propagation using mocked fixtures.
- [x] 6.3 Add offline Apple Swift Testing assertions in `apple/Packages/OutwallKit/Tests/OutwallKitTests/OpenAPIClientContractTests.swift`, `ServerConfigAndInboxTests.swift`, and `ScoutHQParityTests.swift` covering `requiresLeetcode` decoding, `listJobs` query encoding, `FlareInboxViewModel.hideLeetcode` filtering/clearing, `LeetCode` badge gating, `AddCompanySheet` payload fields, and `ExpeditionViewModel.toggleCompanyRequiresLeetcode` success/failure behavior.
- [x] 6.4 Confirm all new tests are automatically picked up by `.github/workflows/ci.yml` and `Makefile`, then run `make check`, `make web-check`, and `make apple-check` locally and confirm all checks pass with zero live network calls.
