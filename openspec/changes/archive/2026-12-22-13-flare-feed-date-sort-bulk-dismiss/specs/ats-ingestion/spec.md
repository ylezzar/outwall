# Spec Delta

## ADDED Requirements

### Requirement: Normalized Posted Timestamp at Ingestion
All ATS connectors SHALL emit a normalized UTC `posted_at` timestamp parsed from their raw date field, and expedition ingestion SHALL persist it to `jobs.posted_at` while keeping the raw `posted_date` string unchanged. Missing or unparseable dates SHALL yield `posted_at = null` without failing ingestion.

#### Scenario: Absolute ATS date formats parse to UTC timestamps
- **WHEN** connectors parse fixtures with Apple `postingDate: "2026-12-10"`, Amazon `posted_date: "December 11, 2026"`, Ashby `publishedAt: "2026-12-09T10:00:00Z"`, SmartRecruiters `releasedDate: "2026-12-08T15:30:00.000Z"`, Greenhouse `updated_at: "2026-12-10T18:00:00Z"`, or Lever `createdAt: 1796900000000`
- **THEN** each `NormalizedJob.posted_at` MUST be the matching UTC datetime (`2026-12-10T00:00:00Z`, `2026-12-11T00:00:00Z`, `2026-12-09T10:00:00Z`, `2026-12-08T15:30:00Z`, `2026-12-10T18:00:00Z`, and the epoch-millisecond equivalent), and `posted_date` MUST stay the raw source string

#### Scenario: Workday relative dates resolve against the fetch time
- **WHEN** Workday returns `postedOn: "Posted Today"`, `"Posted 2 Days Ago"`, `"Posted 30+ Days Ago"`, or an unrecognized phrase, and the fetch date is `2026-12-21`
- **THEN** `posted_at` MUST resolve to `2026-12-21T00:00:00Z`, `2026-12-19T00:00:00Z`, `2026-11-21T00:00:00Z`, or `null` respectively, while `postedOn` is used from the detail payload when the list row has no date

#### Scenario: Missing or unparseable raw dates do not fail ingestion
- **WHEN** an ATS row has no date field or a raw date string that matches no supported format
- **THEN** the connector MUST emit `posted_at = None`, keep the raw `posted_date` as-is (or `None`), and the expedition MUST continue processing remaining jobs

#### Scenario: Re-ingestion refreshes posted_at without erasing known dates
- **WHEN** an expedition re-ingests an existing job whose incoming `posted_at` is a timestamp, versus an existing job whose incoming `posted_at` is `None`
- **THEN** the stored `jobs.posted_at` MUST update to the incoming timestamp in the first case, and MUST keep the stored value in the second case

#### Scenario: Migration backfills posted_at for existing jobs
- **WHEN** the data backfill runs on existing `jobs` rows that hold absolute date formats such as `"2026-12-10"`, `"December 11, 2026"`, ISO timestamps, or epoch milliseconds, as well as stored Workday relative strings or blank values
- **THEN** rows with parseable absolute values MUST receive the normalized UTC `posted_at`, stored Workday relative strings MUST resolve against the job's `last_seen_at` UTC date, rows with unknown or blank values MUST stay `posted_at = null`, and raw `posted_date` values MUST remain unchanged
