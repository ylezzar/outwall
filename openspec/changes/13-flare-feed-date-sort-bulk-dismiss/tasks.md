# Tasks

## 1. Date Normalization and Schema

- [x] 1.1 Add `backend/src/outwall/connectors/dates.py` with `parse_posted_at(raw, *, now=None)` supporting ISO date/datetime, `"December 11, 2026"`, epoch seconds/milliseconds, and Workday relative phrases (`Posted Today`, `Posted Yesterday`, `Posted N Days Ago`, `Posted N+ Days Ago`) anchored to the UTC calendar date of `now`, returning `None` for blank or unknown input; add `posted_at: datetime | None = None` to `NormalizedJob` in `connectors/base.py`. Verify with unit tests in `backend/tests/test_posted_dates.py` covering each format, `Posted 30+ Days Ago`, unknown text, and blank input.
- [x] 1.2 Add nullable `Job.posted_at` (`DateTime(timezone=True)`) to `models.py` and Alembic revision `0009_jobs_posted_at` (revises `0008_dossier_original_yaml_fields`) that adds the column and batch-backfills existing rows with `parse_posted_at(posted_date, now=last_seen_at)`, with `downgrade()` dropping the column. Verify with `make migrate-check` and a backfill test in `backend/tests/test_posted_dates.py` covering ISO, `"December 11, 2026"`, epoch ms, Workday relative strings, and blank values staying `NULL` while raw `posted_date` is unchanged.
- [x] 1.3 Populate `posted_at` in all 7 connectors (`apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`), resolving Workday `postedOn` relative phrases against the UTC fetch time in both `list_jobs` and `fetch_detail`. Verify fixture tests in `backend/tests/test_connectors.py` assert `NormalizedJob.posted_at` and unchanged raw `posted_date` for every connector, including a Workday row whose date comes only from the detail payload.

## 2. Ingestion Persistence

- [x] 2.1 Persist `posted_at` in `run_expedition` for new jobs, refresh it for existing jobs only when the incoming `posted_at` is not `None`, and copy `posted_date`/`posted_at` in `_apply_detail_to_job` when the detail payload carries a date. Verify with tests in `backend/tests/test_api_integration.py` that a new job stores the parsed `posted_at`, re-ingesting with an incoming `None` keeps the stored value, and a detail-supplied Workday date is saved.

## 3. Jobs API: Sort, `posted_at`, and Bulk Dismiss

- [x] 3.1 Add `posted_at: datetime | None = None` to `JobSummaryResponse` and map it in `_to_summary`; add `sort: Literal["score", "posted_desc"] = "score"` to `GET /api/v1/jobs` with `score` ordered by `pre_score DESC, last_seen_at DESC, id ASC` and `posted_desc` ordered by undated-first CASE, `posted_at DESC, first_seen_at DESC, id ASC`. Verify with pytest tests that `posted_desc` puts undated jobs before dated ones, keeps stable non-overlapping pages with accurate `total`, leaves default order unchanged, returns `422` for an invalid `sort`, and includes `posted_at` in list and detail payloads.
- [x] 3.2 Add `BulkDismissResponse` schema, extract the shared `_apply_job_filters` helper from `list_jobs`, and add `POST /api/v1/jobs/dismiss-bulk` (declared above `/{job_id}`) that updates only the active user's matching `scored` rows to `triage_status="dismissed"` with `status_updated_at` and `updated_at`, returns `{"dismissed": count}`, rejects requests with no filter parameters as `400`, and returns `422` for invalid enum filters. Verify with pytest tests covering multi-page dismissal, active-filter narrowing, other users untouched, saved/applied rows untouched, idempotent repeat returning `0`, unscoped `400`, and zero rows changed on rejection.
- [ ] 3.3 Regenerate `docs/openapi.json`, `web/src/api/generated.ts`, and the Swift generated client with `make openapi`, `make web-types`, and `make apple-types`; verify `make openapi-check`, `make web-types-check`, and `make apple-types-check` pass with no drift.

## 4. Web Client and Flare Feed UI

- [ ] 4.1 Add `BulkDismissResponse` and bulk-dismiss filter aliases to `web/src/api/types.ts`, add `dismissBulkJobs(params)` to `web/src/api/client.ts`, and add `useBulkDismissJobs` to `web/src/api/queries.ts` (no optimistic list changes; invalidates `queryKeys.jobsRoot` and job detail on success). Verify with `web` typecheck and Vitest tests in `web/src/features/flare-feed/FlareFeedPage.test.tsx` or `web/src/api/client.test.ts` asserting the `POST /api/v1/jobs/dismiss-bulk` path and query parameters.
- [ ] 4.2 In `FlareFeedPage.tsx`, send `sort: "posted_desc"` on every tab and change the Red Flares tab query to `{ flare: "red", triage_status: "scored" }`; add `formatPostedDate` in `web/src/lib/format.ts` and render the listed date (`Dec 10, 2026`) or `Date not listed` in `JobListItem.tsx` and the `JobInspector.tsx` header. Verify with Vitest tests in `FlareFeedPage.test.tsx` asserting the sort parameter on each tab, the Red tab query, formatted dates, `Date not listed` for `posted_at: null`, and preserved server order.
- [ ] 4.3 Add the `Dismiss all` button on Green, Amber, and Red tabs (disabled when `total == 0`, absent on Saved/Applied) and a new `DismissAllDialog.tsx` with `role="dialog"`, exact count, scope labels, Cancel `autoFocus`, Escape cancel, confirm call to `dismissBulkJobs` with tab plus active filters, query refresh, selection cleanup, `role="status"` result message, and `role="alert"` error keeping the list unchanged. Verify with Vitest tests covering open/cancel with zero API calls, confirm request and result message, failure alert, and button visibility per tab.

## 5. Integration Verification

- [ ] 5.1 Extend `web/e2e/smoke.spec.ts` mock handlers for `GET /api/v1/jobs` (including `sort=posted_desc` responses with undated jobs first) and `POST /api/v1/jobs/dismiss-bulk`, and add a Playwright flow covering date labels and the confirmed Dismiss all action; verify `make web-check` passes.
- [ ] 5.2 Run `make check`, `make web-check`, and `make apple-check`, and confirm `.github/workflows/ci.yml` runs the new backend tests (`pytest -v backend/tests`), web tests (`npm test`, `npm run test:e2e`), and Apple contract check with zero live network calls.

## Workflow follow-up

- Work on `feat/13-flare-feed-date-sort-bulk-dismiss`; commit locally with Conventional Commit messages after each task group passes its checks. Never push without explicit instruction.
- Open a Pull Request using `.github/pull_request_template.md` after all checks pass.
