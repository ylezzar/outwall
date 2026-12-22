# Proposal

## Why

The Flare Feed lists jobs by pre-score, not by the date the job was listed. A tab with 300+ jobs, such as Amber Flares, hides the newest roles far down the list. The raw `posted_date` string also has a different format per ATS connector (for example `"2026-12-10"`, `"December 11, 2026"`, `"Posted 2 Days Ago"`, and epoch milliseconds), so clients cannot sort on it. Some postings have no date at all.

Clearing a large tab also takes too long: a user must dismiss 300+ jobs one at a time. A single "Dismiss all" action with a clear confirmation dialog removes that work. In addition, the Red Flares tab currently shows dismissed jobs because its query filters only on `flare=red`.

## What Changes

Introduce **13-flare-feed-date-sort-bulk-dismiss** — a full-stack slice with a jobs schema migration — so the Flare Feed lists jobs newest first by listed date, handles jobs with no date, lets users dismiss all remaining jobs in a tab after confirmation, and explains where dismissed jobs go:

- **Normalized date at ingestion:** add a nullable UTC timestamp `jobs.posted_at` parsed from each connector's raw `posted_date` when the job is fetched. Workday relative strings (for example `"Posted 2 Days Ago"`) are resolved against the fetch time. The raw `posted_date` string is kept for display. A migration backfills `posted_at` for existing rows with the same parser.
- **Newest-first sort on the jobs API:** `GET /api/v1/jobs` gains a `sort` query parameter: `score` (default, current behavior) and `posted_desc` (`posted_at` newest first, with undated jobs at the top, then `first_seen_at` newest first). Job payloads expose `posted_at`.
- **Date in the Flare Feed:** the web Flare Feed requests `sort=posted_desc` for every tab and shows the listed date on each job row and in the inspector header. Jobs with no date show a `Date not listed` label and appear at the top of the list.
- **Red Flares tab fix:** the Red Flares tab query adds `triage_status=scored`, so dismissed, saved, and applied red jobs leave the tab.
- **Bulk dismiss endpoint:** new `POST /api/v1/jobs/dismiss-bulk` that takes the same filter parameters as `GET /api/v1/jobs` (the current tab plus active filters). It sets `triage_status="dismissed"` on every matching job of the active user that is currently `scored`, across all pages, and returns the count. It rejects a request with no filter parameters.
- **Dismiss all button and confirmation dialog:** Green, Amber, and Red Flare tabs show a `Dismiss all` button. It opens a dialog that names the exact count and the scope (tab and active filters). Cancel has default focus, there is no keyboard shortcut, and the confirm action calls the bulk endpoint and shows a result message.

## In-Scope

- `posted_at` column, Alembic migration with data backfill, and parsing for all 7 connectors (Apple, Amazon, Workday, Greenhouse, Lever, Ashby, SmartRecruiters).
- `sort` query parameter and `posted_at` response field on the jobs API, with OpenAPI, TypeScript, and Swift generated contract updates.
- Web Flare Feed date display, newest-first order, undated-at-top behavior, Red tab filter fix, and the bulk dismiss button with confirmation dialog.
- Offline backend and frontend tests with recorded fixtures, wired into `make check` / `make web-check` and CI.

## Out-of-Scope

- A user-facing sort toggle (the Flare Feed always sorts newest first; the API keeps `score` as default for other clients).
- An "older than X days" bulk dismiss option.
- A Dismissed tab, archive view, or Undo action for dismissed jobs (dismissed jobs stay in the database as `triage_status="dismissed"` and stay hidden from the feed).
- Bulk dismiss on the Saved and Applied tabs.
- Apple SwiftUI UI changes (only the generated OpenAPI contract is refreshed).
- Re-fetching ATS portals to correct stored dates (backfill uses only stored `posted_date` values; Workday relative strings already past their fetch time resolve to the fetch-time value or stay undated).

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `ats-ingestion`: connectors and expedition ingestion populate a normalized UTC `posted_at` from each ATS date format, including Workday relative dates resolved at fetch time.
- `expedition-api`: `GET /api/v1/jobs` adds `sort=score|posted_desc` and a `posted_at` field; new `POST /api/v1/jobs/dismiss-bulk` endpoint with filter-scoped scored-only dismissal.
- `scout-hq-web-app`: Flare Feed tabs request newest-first sort and the Red tab adds `triage_status=scored`; rows and inspector show listed date or `Date not listed`; triage tabs get a `Dismiss all` button with a confirmation dialog.

## Impact

- Backend: `models.py` (`Job.posted_at`), new Alembic migration `0009`, `connectors/*` and `services/expedition.py` (date normalization), `schemas.py`, `api/routes_jobs.py`, `services/scoring.py`, tests under `backend/tests/`.
- Contracts: `docs/openapi.json`, `web/src/api/generated.ts`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/`.
- Web: `web/src/api/types.ts`, `web/src/api/client.ts`, `web/src/api/queries.ts`, `web/src/features/flare-feed/FlareFeedPage.tsx`, `JobListItem.tsx`, `JobInspector.tsx`, a new confirmation dialog component, `web/src/lib/format.ts`, Vitest tests and `web/e2e/smoke.spec.ts`.
- No new dependencies. No changes to salary, tailoring, scheduling, or notification behavior.
