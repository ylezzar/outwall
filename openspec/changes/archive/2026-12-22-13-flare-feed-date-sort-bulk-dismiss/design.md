# Design

## Context

See `proposal.md` for motivation and `specs/` for the behavior contract.

- `jobs.posted_date` is a nullable `String(64)` in the shared `jobs` catalog. Each connector stores a raw ATS string: Apple `postingDate` (`"2026-12-10"`), Amazon `posted_date` (`"December 11, 2026"`), Workday `postedOn` (`"Posted Today"`, `"Posted 2 Days Ago"`), Greenhouse `updated_at` (ISO), Lever `createdAt` (epoch ms), Ashby `publishedAt` (ISO `Z`), SmartRecruiters `releasedDate` (ISO `.000Z`).
- `run_expedition` copies `norm_job.posted_date` to `Job.posted_date` for new jobs and overwrites it for existing jobs. `_apply_detail_to_job` currently does not copy posted dates from detail payloads.
- `GET /api/v1/jobs` filters by user-scoped columns and sorts by `pre_score DESC, last_seen_at DESC` with `limit`/`offset` pagination (web uses 50 per page).
- The web Flare Feed runs each tab with `triage_status=scored` for Green and Amber, `triage_status=saved|applied` for Saved and Applied, and only `flare=red` for Red.
- The database is SQLite locally and Postgres-compatible. Alembic head is `0008_dossier_original_yaml_fields`.

## Goals / Non-Goals

**Goals:**
- Store one normalized UTC timestamp per job so the API can sort by listed date with stable pagination.
- Put undated jobs first under newest-first order, as the most recent.
- Dismiss every scored job in the current tab plus active filters in one atomic API call.
- Keep the API default order (`score`) unchanged for existing clients such as the Apple app.

**Non-Goals:**
- No sort toggle in the web UI.
- No background re-fetch of portals to correct dates.
- No Dismissed tab, restore action, or Undo.
- No change to the Apple SwiftUI UI code.

## Shared vs. User-Scoped Data Boundary

- **Shared Ingestion Catalog (`jobs`, `companies`):** `jobs.posted_at` is a new nullable UTC `DateTime(timezone=True)` derived only from public ATS data. It is shared by all users and has no `user_id`. The migration only adds and backfills this column.
- **User-Scoped Tables (`user_job_states`, keyed by `user_id` FK):** Bulk dismiss only writes `user_job_states` rows that belong to the active user and have `triage_status == "scored"`, updating `triage_status`, `status_updated_at`, and `updated_at`. Notes, tailor links, and `saved`/`applied`/`dismissed` rows are untouched.

## Decisions

### 1. Normalized `jobs.posted_at` column and shared parser
- Add `Job.posted_at: datetime | None` (`DateTime(timezone=True)`, nullable, no default for existing rows).
- New helper module `backend/src/outwall/connectors/dates.py` with `parse_posted_at(raw: str | None, *, now: datetime | None = None) -> datetime | None`. It never raises; unknown or blank input returns `None`.
- Supported inputs:
  - ISO date or datetime (`YYYY-MM-DD`, `YYYY-MM-DDTHH:MM:SS[.fff][Z|±HH:MM]`) -> converted to UTC; date-only becomes `00:00:00Z`.
  - `"December 11, 2026"` (`%B %d, %Y`) -> `00:00:00Z`.
  - All-digit epoch values (`createdAt`) -> UTC datetime from milliseconds (`>= 1e11`) or seconds.
  - Workday relative phrases (case-insensitive): `Posted Today` -> 0 days, `Posted Yesterday` -> 1 day, `Posted N Days Ago` / `Posted N+ Days Ago` -> N days, anchored to the UTC calendar date of `now` at `00:00:00Z`.
- Add `NormalizedJob.posted_at: datetime | None = None`. Each connector sets `posted_at = parse_posted_at(raw, now=...)` next to its existing raw `posted_date`; Workday resolves relative strings with the UTC fetch time at parse time. Raw `posted_date` stays unchanged.
- **Alternative rejected:** sorting and parsing `posted_date` in SQL or client code. Formats differ per connector, relative strings go stale, and client sort only reorders the current 50-row page.

### 2. Ingestion persistence rules
- New job: set `posted_date=norm_job.posted_date`, `posted_at=norm_job.posted_at`.
- Existing job: always refresh `posted_date` as today; update `posted_at` only when `norm_job.posted_at` is not `None`, so a later run without a date never erases a known date. Workday relative values refresh on each run against the new fetch time.
- `_apply_detail_to_job` copies `posted_date` and `posted_at` from the detail payload when present, so Workday dates that only appear in detail JSON are persisted.
- **Failure mode:** a bad or new ATS date format yields `posted_at = None`; ingestion logic continues and the job is shown as `Date not listed` at the top of the feed.

### 3. Migration and backfill
- New Alembic revision `0009_jobs_posted_at` (revises `0008_dossier_original_yaml_fields`): add nullable `posted_at` column to `jobs`; then stream existing rows in batches and fill `posted_at` with `parse_posted_at(posted_date, now=last_seen_at)`. Absolute values parse directly; stored Workday relative strings resolve against `last_seen_at` (their last fetch time); unknown or blank values stay `NULL`. Raw `posted_date` is never changed.
- Downgrade drops `posted_at`.
- **Idempotency:** the backfill runs once per database upgrade. Column existence is checked through inspector just like earlier migrations, so a re-run on an already migrated schema is a no-op.

### 4. API sort parameter
- `GET /api/v1/jobs` gains `sort: Literal["score", "posted_desc"] = "score"`; invalid values return `422` from FastAPI validation.
- Order expressions:
  - `score`: `pre_score DESC, last_seen_at DESC, id ASC` (existing order plus stable tie-break).
  - `posted_desc`: `CASE WHEN posted_at IS NULL THEN 0 ELSE 1 END ASC, posted_at DESC, first_seen_at DESC, id ASC`.
- **Why a CASE expression instead of `NULLS FIRST`:** the CASE form gives identical results on SQLite and Postgres without relying on SQLite `NULLS FIRST` support, and `id ASC` keeps pagination stable across pages.
- `JobSummaryResponse` (inherited by `JobDetailResponse`) adds `posted_at: datetime | None = None`; `_to_summary` maps it from `Job.posted_at`.
- The web Flare Feed always passes `sort=posted_desc`; `pending-batch` and other clients keep their current order.

### 5. Bulk dismiss endpoint
- New `POST /api/v1/jobs/dismiss-bulk` in `routes_jobs.py`, declared above `/{job_id}`. It accepts the same filter parameters as `GET /api/v1/jobs` (no `limit`, `offset`, or `sort`) and returns `BulkDismissResponse {dismissed: int}`.
- Extract a shared `_apply_job_filters(stmt, ...)` helper so list and bulk dismiss use one filter definition (including the territory `id OR slug` match and the `search` ILIKE over title, location, team, description).
- Reject requests where no filter parameter is set or `search` is blank with `400 Bad Request`; this prevents an accidental account-wide dismiss.
- Implementation: build a subquery of matching `user_job_states.id` joined to `jobs`/`territories` with `user_id == active user` and `triage_status == "scored"`, then run `UPDATE user_job_states SET triage_status='dismissed', status_updated_at=now, updated_at=now WHERE id IN (subquery) AND triage_status='scored'`. The repeated `triage_status == "scored"` guard means a job marked saved or applied concurrently is never overwritten. `dismissed` is the update row count. Commit once.
- **Idempotency:** a second identical call matches no scored rows and returns `{"dismissed": 0}`.
- **Alternative rejected:** looping `PATCH /api/v1/jobs/{id}/status` from the browser; 300+ calls are slow and fail partway through.

### 6. Web Flare Feed changes
- `FlareFeedPage.tsx`:
  - Add `sort: "posted_desc"` to `queryParams` for every tab.
  - Change the Red Flares tab query to `{ flare: "red", triage_status: "scored" }`.
  - Add a `Dismiss all` button beside the count on `green`, `amber`, and `red` tabs only, disabled when `total == 0` or the list is loading.
  - New `DismissAllDialog.tsx` (`role="dialog"`, `aria-modal="true"`): shows the exact count from the current list query `total`, the tab label, and each active filter label. Cancel has `autoFocus`; Escape cancels. Confirm button reads `Dismiss N roles` (rose style) and shows a busy state while the request runs. No keyboard shortcut opens it, and `useTriageShortcuts` already ignores key events while any `[role='dialog']` exists.
  - On confirm: call `POST /api/v1/jobs/dismiss-bulk` with the tab's `flare`/`triage_status` plus active filters; on success close the dialog, reset `offset` to `0`, invalidate `["jobs"]` queries and the selected job detail, clear selection and mobile drawer when empty, and show a `role="status"` message using the server's `dismissed` count. On error keep the dialog open with a `role="alert"` message and do not change the list.
- `queries.ts`: add `useBulkDismissJobs` mutation (no optimistic list edits; invalidates `queryKeys.jobsRoot` and selected job detail on success).
- `client.ts`: add `dismissBulkJobs(params)` that calls `requestJson<BulkDismissResponse>("/api/v1/jobs/dismiss-bulk", { method: "POST" }, params)`.
- `lib/format.ts`: add `formatPostedDate(postedAt)` using `Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" })` -> `Dec 10, 2026`. Rows and inspector header show `Date not listed` when `posted_at` is `null`. Formatting in UTC prevents a local-timezone day shift.
- **Alternative rejected:** a sort dropdown; not requested, and the feed should always show newest first.

### 7. Contract synchronization
- Regenerate `docs/openapi.json` (`make openapi`), `web/src/api/generated.ts` (`make web-types`), and the Swift generated client (`make apple-types`) in the same change. Add `BulkDismissResponse` and `sort` to web type aliases in `web/src/api/types.ts`.

## Risks / Trade-offs

- [Workday relative dates anchor to UTC midnight of the fetch date, not the portal's local timezone] -> Dates can be off by up to one day; only ordering among near-equal dates is affected. Documented in the parser.
- [Workday says "Posted 30+ Days Ago", which is a lower bound] -> Resolve `N+` to exactly N days before the fetch date; sorting among very old Workday jobs is approximate but deterministic.
- [Stale confirmation count if jobs change between list load and confirm] -> Server returns the actual `dismissed` count and the result message reports that value; the endpoint only touches `scored` rows.
- [A broad API call could dismiss more than intended] -> Endpoint rejects requests with zero filters (400), UI always sends the tab query, and only `scored` rows change.
- [Existing `posted_date` values have no fetch time for relative Workday strings] -> Backfill anchors them to `last_seen_at`; the next Workday fetch refreshes them with the current fetch date.
- [Phrase changes in Workday (new wording for relative dates)] -> Parser returns `None`; job shows `Date not listed` at the top instead of failing ingestion.

## Migration Plan

1. Backend first: add parser and column, apply Alembic `0009_jobs_posted_at` (adds nullable column, batched backfill).
2. Ship API changes (`sort`, `posted_at`, `dismiss-bulk`) and regenerate `docs/openapi.json`, web and Swift generated contracts.
3. Ship web UI changes after the API supports `sort=posted_desc` and `dismiss-bulk`.
4. Rollback: revert web and backend code, run `alembic downgrade 0008_dossier_original_yaml_fields` to drop `posted_at`. No user-scoped data is changed by the migration, so dismissed states and notes stay intact.
