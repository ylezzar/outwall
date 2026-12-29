# Proposal

## Why

Candidates preparing for software engineering interviews often want to quickly distinguish companies that gate hiring on LeetCode-style data structures and algorithms (DSA) screens from companies that emphasize practical coding, systems design, or domain expertise. Today, Outwall tracks `broad_portal` on companies, but neither the company catalog nor the Flare Feed surfaces interview style, so users must mentally track which employers require LeetCode prep and cannot hide them while triaging roles.

## What Changes

Introduce **18-company-leetcode-tag** — a cohesive vertical slice across database, API, OpenAPI contracts, Web Scout HQ, and Apple SwiftUI clients — adding a dedicated boolean `requires_leetcode` flag on the shared `companies` catalog table, surfacing it as a job-level badge and filter, and pre-tagging researched Tier 1 and Tier 2 employers without changing Flare scoring:

- **Company schema & migration:** add non-null `companies.requires_leetcode` (default `false`) in SQLAlchemy and Alembic migration `0010_company_requires_leetcode.py`, including a one-time backfill for 22 researched LeetCode-heavy company IDs (Tier 1 + Tier 2) only when the column is first created.
- **Seed catalog pre-tagging:** mark all 22 Tier 1 + Tier 2 companies with `"requires_leetcode": true` in `backend/seed/defaults.json` (remaining 40 of 62 seeded companies default to `false`). The migration backfill `WHERE id IN (...)` safely handles older databases that may lack any seeded ID.
  - **Tier 1 (9):** `amazon`, `apple`, `databricks`, `google`, `meta`, `microsoft`, `oracle`, `snap`, `uber`
  - **Tier 2 (13):** `arista`, `broadcom`, `cisco`, `crowdstrike`, `datadog`, `fortinet`, `netskope`, `nvidia`, `paloaltonetworks`, `purestorage`, `qualcomm`, `samsung`, `zscaler`
- **API & job-level exposure:**
  - Expose `requires_leetcode` on `CompanyCreate` (default `false`), `CompanyUpdate` (optional), and `CompanyResponse`.
  - Expose `requires_leetcode` on `JobSummaryResponse` (and inherited `JobDetailResponse`) joined from `companies`.
  - Add optional `requires_leetcode: bool | None` query filtering to `GET /api/v1/jobs` and `POST /api/v1/jobs/dismiss-bulk` (counting it as a valid filter scope for bulk dismiss).
  - Leave Stage-2 filtering, `GET /api/v1/jobs/pending-batch`, Stage-3 AI scoring, prompts, and hard rules completely untouched.
- **Multi-client contract sync:** regenerate `docs/openapi.json`, `web/src/api/generated.ts`, and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/` so all clients share one source of truth.
- **Web Scout HQ UI:**
  - Add a `"LeetCode Interviews"` switch to `CompanyFormModal` and a violet `LeetCode` badge on tagged company rows in `CompanySourcesSection`.
  - Add a violet `LeetCode` badge on `JobListItem` and `JobInspector` when `job.requires_leetcode` is `true`.
  - Add a `"Hide LeetCode"` toggle button in the Flare Feed filter bar (`requires_leetcode=false`), wired into pagination reset, `Clear`, and the `Dismiss all` confirmation dialog scope.
- **Apple SwiftUI UI (macOS + iOS parity):**
  - Encode `requires_leetcode` in `JobListQuery` and `FlareInboxBucket.makeQuery`.
  - Add a `"Hide LeetCode"` filter chip to `FlareListView` backed by `FlareInboxViewModel`, wired into `hasActiveFilters` and `Clear`.
  - Render a violet `LeetCode` badge in `FlareRowView` and `JobDetailView` when `job.requiresLeetcode` is `true`.
  - Render a violet `LeetCode` badge and toggle action on company rows in `ExpeditionsView` (calling `PATCH /api/v1/companies/{id}` and refreshing inbox jobs) plus a `"LeetCode Interviews"` toggle in `AddCompanySheet`.

## In-Scope

- `companies.requires_leetcode` ORM column, Alembic migration `0010_company_requires_leetcode.py` with idempotent guard and one-time 22-ID backfill, and `seed_defaults` support.
- Pre-tagging the 22 researched Tier 1 + Tier 2 company IDs in `backend/seed/defaults.json` (out of 62 seeded companies).
- Company and Job Pydantic schemas, `JOIN companies` in job query routes, and `requires_leetcode` query filter on `GET /api/v1/jobs` and `POST /api/v1/jobs/dismiss-bulk`.
- Regenerated OpenAPI 3.1 schema, TypeScript generated contract, and Swift generated contract.
- Web UI badges, company modal switch, and Flare Feed `"Hide LeetCode"` toggle (including `DismissAllDialog` scope).
- Apple SwiftUI `OutwallAPI`, `OutwallCore`, and `OutwallUI` parity for `LeetCode` badges, `"Hide LeetCode"` filter chip, and company-level editing/toggling.
- Offline tests with recorded/mocked fixtures across backend (`pytest`), web (`Vitest` + `Playwright`), and Apple (`swift test`), covered by `Makefile` and `.github/workflows/ci.yml`.

## Out-of-Scope

- A general multi-tag taxonomy or free-form user-defined company tags.
- Per-user company tag overrides (interview style stays a shared catalog attribute on `companies`, mirroring `broad_portal`).
- Any change to Flare AI scoring, score weights, LLM prompts, `PendingBatchJobItem`, or hard-rule Dealbreakers.
- A dedicated `"Only LeetCode"` UI filter toggle (the API supports both `requires_leetcode=true` and `requires_leetcode=false`, while Web and Apple UIs expose a single `"Hide LeetCode"` toggle).
- Editing existing `Job.description_text` or re-fetching ATS portals.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `expedition-api`: add `requires_leetcode` to company CRUD, additive seeding, migration backfill, job summary/detail responses, and `GET /api/v1/jobs` + `POST /api/v1/jobs/dismiss-bulk` filtering while keeping scoring untouched.
- `scout-hq-web-app`: add `"LeetCode Interviews"` switch in `CompanyFormModal`, violet `LeetCode` badges on company rows, `JobListItem`, and `JobInspector`, and `"Hide LeetCode"` filter toggle in the Flare Feed (including bulk-dismiss scope).
- `apple-openapi-client`: regenerate Swift 6 DTOs with `requiresLeetcode` and encode `requires_leetcode` query filtering in `JobListQuery` / `OutwallAPIClient.listJobs`.
- `apple-flare-inbox`: render violet `LeetCode` badges on `FlareRowView` and `JobDetailView` and add a `"Hide LeetCode"` filter chip in `FlareListView` / `FlareInboxViewModel`.
- `apple-scout-hq-parity`: display `LeetCode` badges on company rows in `ExpeditionsView`, add company toggle action via `PATCH /api/v1/companies/{id}`, and add `"LeetCode Interviews"` toggle in `AddCompanySheet`.

## Impact

- **Backend:** `backend/src/outwall/models.py`, `backend/alembic/versions/0010_company_requires_leetcode.py`, `backend/src/outwall/seed.py`, `backend/seed/defaults.json`, `backend/src/outwall/schemas.py`, `backend/src/outwall/api/routes_companies.py`, `backend/src/outwall/api/routes_jobs.py`, `backend/src/outwall/services/scoring.py` (response serialization only if returning `JobDetailResponse` via `routes_jobs.py`), and `backend/tests/`.
- **Contracts:** `docs/openapi.json`, `web/src/api/generated.ts`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/`.
- **Web:** `web/src/api/types.ts`, `web/src/api/client.ts`, `web/src/features/companies/CompanyFormModal.tsx`, `web/src/features/companies/CompanySourcesSection.tsx`, `web/src/features/flare-feed/FlareFeedPage.tsx`, `web/src/features/flare-feed/JobListItem.tsx`, `web/src/features/flare-feed/JobInspector.tsx`, and Vitest / Playwright tests.
- **Apple:** `apple/Packages/OutwallKit/Sources/OutwallAPI/OutwallAPIClient.swift`, `apple/Packages/OutwallKit/Sources/OutwallCore/InboxModels.swift`, `apple/Packages/OutwallKit/Sources/OutwallCore/FlareInboxViewModel.swift`, `apple/Packages/OutwallKit/Sources/OutwallCore/ExpeditionViewModel.swift`, `apple/Packages/OutwallKit/Sources/OutwallUI/Theme/OutwallTheme.swift`, `apple/Packages/OutwallKit/Sources/OutwallUI/Views/FlareListView.swift`, `apple/Packages/OutwallKit/Sources/OutwallUI/Views/FlareRowView.swift`, `apple/Packages/OutwallKit/Sources/OutwallUI/Views/JobDetailView.swift`, `apple/Packages/OutwallKit/Sources/OutwallUI/Views/ExpeditionsView.swift`, and `apple/Packages/OutwallKit/Tests/OutwallKitTests/`.
- **Dependencies:** no new Python, npm, or SwiftPM dependencies.
