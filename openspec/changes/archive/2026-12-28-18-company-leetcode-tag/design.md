# Design

## Context

Outwall already models `companies` as a shared catalog table with a boolean flag `broad_portal`, and separates shared ingestion records (`companies`, `jobs`, `expeditions`) from user-scoped tables (`territories`, `dossiers`, `user_job_states`, `tailor_sessions`, `scoring_queue_items`, `scoring_worker_state`, `user_schedules`). Web and Apple clients share one OpenAPI 3.1 contract (`docs/openapi.json`) generated into `web/src/api/generated.ts` and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/`.

See `proposal.md` for motivation and scope boundaries, and `specs/` for behavioral requirements.

`origin/main` includes Slice 17 (`3c67e32`), so `backend/seed/defaults.json` seeds all 62 companies including all 22 Tier 1 + Tier 2 target IDs (`meta` included).

## Goals / Non-Goals

**Goals:**
- Represent LeetCode-style interview requirements as a single normalized boolean (`companies.requires_leetcode`) on the shared company catalog with zero schema duplication onto `jobs`.
- Propagate `requires_leetcode` cleanly through company CRUD, job summary/detail reads, job filtering, and bulk dismissal across Backend, Web, and Apple SwiftUI.
- Pre-tag the 22 researched Tier 1 + Tier 2 companies idempotently via seed defaults and a one-time migration backfill without ever clobbering later user edits.
- Keep Flare scoring, hard rules, prompts, and `pending-batch` completely untouched.

**Non-Goals:**
- Multi-tag taxonomy, custom tags, or per-user company tag overrides.
- Automatically detecting interview format from job descriptions or external sites.
- Adding an `"Only LeetCode"` UI button (the API supports both `true` and `false`; UIs provide `"Hide LeetCode"`).

## Decisions

### 1. Data Model Placement: Shared Catalog vs. User-Scoped Tables

- **Shared Ingestion / Catalog tables (modified):**
  - `companies`: add `requires_leetcode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())` (same pattern as `broad_portal` and `Territory.remote_only`).
  - `jobs`: unchanged. `requires_leetcode` is derived via SQL `JOIN` against `companies` so toggling a company immediately updates every job's badge and filter outcome with zero backfill drift.
  - `expeditions`: unchanged.
- **User-Scoped tables (`user_id` FK — unchanged):**
  - `dossiers`, `territories`, `user_job_states`, `tailor_sessions`, `scoring_queue_items`, `scoring_worker_state`, `user_schedules`: untouched.

*Alternative considered:* Storing a denormalized flag on `jobs` or a JSON `tags` array on `companies`. Rejected because denormalizing onto `jobs` creates stale state when a company is toggled, and a free-form `tags` array adds normalization/UX complexity unneeded for a single boolean signal.

### 2. Migration Strategy & Idempotency (`0010_company_requires_leetcode.py`)

- Revision `0010_company_requires_leetcode` revises `0009_jobs_posted_at`.
- Compatible with both SQLite and PostgreSQL using `op.batch_alter_table("companies")` and `sa.Boolean(), nullable=False, server_default=sa.false()`.
- Idempotency guard: inspect `inspector.get_columns("companies")`; add the column and run the one-time backfill `UPDATE` **only if** `"requires_leetcode"` is not yet present.
- One-time backfill uses a constant tuple `_LEETCODE_COMPANY_IDS` containing the 22 researched Tier 1 + Tier 2 IDs:
  - Tier 1 (9): `amazon`, `apple`, `databricks`, `google`, `meta`, `microsoft`, `oracle`, `snap`, `uber`
  - Tier 2 (13): `arista`, `broadcom`, `cisco`, `crowdstrike`, `datadog`, `fortinet`, `netskope`, `nvidia`, `paloaltonetworks`, `purestorage`, `qualcomm`, `samsung`, `zscaler`
- Executing `WHERE id IN (...)` is safe even if an older database lacks any ID: SQL matches only existing rows and updates 0 rows for absent IDs.
- Downgrade checks column existence before dropping `requires_leetcode` via `batch_alter_table`.

### 3. Additive Seeding (`seed_defaults`)

- `backend/seed/defaults.json` marks all 22 Tier 1 + Tier 2 entries with `"requires_leetcode": true` and the remaining 40 entries with `"requires_leetcode": false`.
- `seed_defaults()` passes `requires_leetcode=bool(comp.get("requires_leetcode", False))` **only** when inserting a missing company ID. Existing rows are never overwritten, preserving manual user toggles across restarts.

### 4. API & Query Join Strategy

- `backend/src/outwall/schemas.py`:
  - `CompanyCreate`: `requires_leetcode: bool = False`
  - `CompanyUpdate`: `requires_leetcode: bool | None = None`
  - `CompanyResponse`: `requires_leetcode: bool = False` (or `bool` since DB column is non-null)
  - `JobSummaryResponse`: `requires_leetcode: bool = False` (inherited automatically by `JobDetailResponse`)
  - `PendingBatchJobItem`: unchanged (scoring isolation).
- `backend/src/outwall/api/routes_companies.py`: pass `requires_leetcode=payload.requires_leetcode` in `create_company`. `update_company` already uses `model_dump(exclude_unset=True)`, so partial updates cleanly toggle `requires_leetcode` without touching other fields.
- `backend/src/outwall/api/routes_jobs.py`:
  - Join `Company` (`Company.id == Job.company_id`) in `list_jobs`, `get_job`, and `dismiss_bulk_jobs` — single query per endpoint, zero N+1 lookups.
  - `_to_summary` and `_to_detail` accept `requires_leetcode: bool` from `company.requires_leetcode`.
  - `patch_job_status` reads `job.company.requires_leetcode` (or joins `Company` in `update_job_status`) so the returned `JobDetailResponse` includes the live flag.
  - `_apply_job_filters` adds `if requires_leetcode is not None: stmt = stmt.where(Company.requires_leetcode.is_(requires_leetcode))`.
  - `dismiss_bulk_jobs` accepts `requires_leetcode: bool | None = Query(default=None)` and includes it inside `effective_filters` so `?requires_leetcode=false` is accepted as a valid scoped bulk dismiss while completely empty requests still return `400 Bad Request`.
  - FastAPI validates `requires_leetcode` as a boolean query parameter and returns `422 Unprocessable Entity` for invalid values (e.g., `?requires_leetcode=maybe`).

### 5. Web UI & Cache Invalidation

- Visual token: violet pill (`bg-violet-500/15 text-violet-300 ring-1 ring-violet-500/30` / border variant on inspector) labeled `LeetCode`, visually distinct from Emerald (Green / Remote / Enabled), Amber (Amber / Hybrid / Broad Portal), Sky (Saved / Remote list chip), and Rose (Red / Error).
- `CompanyFormModal.tsx`: `"LeetCode Interviews"` switch (`role="switch"`) alongside `Broad Portal` and `Enabled` in both create and edit modes.
- `CompanySourcesSection.tsx`: violet `LeetCode` badge on rows with `company.requires_leetcode`.
- Mutation cache invalidation: ensure company create/update mutations invalidate `["jobs"]` in addition to `["companies"]` (when `requires_leetcode` changes) so job badges and active filters update immediately without manual refresh.
- `FlareFeedPage.tsx`:
  - Add `hideLeetcode` boolean state (`useState(false)`), rendering a `"Hide LeetCode"` toggle button (`aria-pressed={hideLeetcode}`) in the filter bar.
  - Pass `requires_leetcode: hideLeetcode ? false : undefined` into both `useJobs` and `useBulkDismissJobs`.
  - Reset `offset` to `0` on toggle, include `hideLeetcode` in `hasFilters` / `clearFilters()`, and push `"LeetCode: Hidden"` into `activeFilterLabels` so `DismissAllDialog` clearly names the active scope.
- `JobListItem.tsx` & `JobInspector.tsx`: render the violet `LeetCode` badge when `job.requires_leetcode` is `true`.

### 6. Apple SwiftUI Parity

- `OutwallTheme.swift`: add `OutwallTheme.violet` (`#A78BFA` / RGB `0xA7, 0x8B, 0xFA` or `#8B5CF6`) and a reusable `LeetCodeBadgeView` capsule matching the Web badge style.
- `OutwallAPIClient.swift`: add `requiresLeetcode: Bool? = nil` to `JobListQuery` and append `URLQueryItem(name: "requires_leetcode", value: requiresLeetcode ? "true" : "false")` when non-nil.
- `InboxModels.swift`: add `requiresLeetcode: Bool? = nil` parameter to `FlareInboxBucket.makeQuery`.
- `FlareInboxViewModel.swift`:
  - Add `public var hideLeetcode: Bool = false`.
  - Include `hideLeetcode` in `hasActiveFilters`, `applyFilters(hideLeetcode:)`, and `clearFilters()`.
  - Pass `requiresLeetcode: hideLeetcode ? false : nil` into `selectedBucket.makeQuery(...)`.
- `FlareListView.swift`: add `"Hide LeetCode"` toggle chip in `filterBar` (tapping flips `hideLeetcode` and reloads with `offset = 0`).
- `FlareRowView.swift` & `JobDetailView.swift`: render `LeetCodeBadgeView()` when `job.requiresLeetcode` is `true`.
- `ExpeditionViewModel.swift` & `ExpeditionsView.swift`:
  - Add `toggleCompanyRequiresLeetcode(_ company: CompanyResponse)` calling `PATCH /api/v1/companies/{id}` with `CompanyUpdate(requiresLeetcode: !company.requiresLeetcode)` and invoking `onCompaniesChanged` (which in `AppEnvironment` reloads inbox jobs so job badges/filters stay fresh; check `AppEnvironment.swift` during implementation to confirm `onCompaniesChanged` refreshes jobs as well as reference data).
  - Render `LeetCodeBadgeView()` on company rows where `company.requiresLeetcode` is `true`, plus a context-menu toggle action (`"Mark LeetCode"` / `"Remove LeetCode Tag"`).
  - Add `Toggle("LeetCode Interviews", isOn: $requiresLeetcode)` in `AddCompanySheet` sending `requiresLeetcode` on `CompanyCreate`.

## Failure Modes & Risks / Trade-offs

- **Invalid query parameter (`?requires_leetcode=invalid`):** rejected by FastAPI with `422 Unprocessable Entity` with zero DB mutations.
- **Unscoped bulk dismiss:** `POST /api/v1/jobs/dismiss-bulk` without any filter continues to return `400 Bad Request`; passing `requires_leetcode=false` is explicitly treated as a valid filter scope.
- **Failed company toggle mutation (Web / Apple):** neither client mutates local state optimistically before `PATCH` succeeds, and both surface the server error message while keeping the existing row state intact.
- **Contract drift across 3 targets:** caught deterministically by `make openapi-check`, `make web-types-check`, and `make apple-types-check` in CI.
- **Trade-off — shared catalog vs. per-user override:** a single user can toggle any company's flag directly, which is ideal for self-hosted personal use. In a future multi-user SaaS mode, per-user interview-style overrides can be layered in a separate user-scoped table without migrating `companies`.
