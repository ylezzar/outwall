# Spec Delta

## MODIFIED Requirements

### Requirement: Job Query and Pending-Batch Export
The API SHALL expose `GET /api/v1/jobs` (with `triage_status`, `flare`, `landing_odds`, `salary_status`, `workplace_type`, `company_id`, `territory_id`, `min_pre_score`, `search`, `sort`, and pagination), `GET /api/v1/jobs/{id}`, and `GET /api/v1/jobs/pending-batch`. Job payloads SHALL include `workplace_type`, `posted_at`, Stage-3 scoring, triage, and resume-tailoring metadata (`tailored_resume_count`, `applied_tailor_session_id`).

#### Scenario: Pending-batch endpoint returns full JD context for Stage-3 scoring
- **WHEN** a client calls `GET /api/v1/jobs/pending-batch?limit=25`
- **THEN** the response MUST return up to 25 jobs in `pending_flare` state ordered by `pre_score` descending, each including `description_text`, `workplace_type`, `matched_territory`, `min_base_floor`, and `salary_status`

#### Scenario: Filtering jobs by flare and landing odds returns matching scored jobs
- **WHEN** a client calls `GET /api/v1/jobs?flare=green&landing_odds=High`
- **THEN** the response MUST return only jobs for the active user whose `flare == "green"` and `landing_odds == "High"`, including `landing_odds`, `scoring_provider`, `scoring_model`, and `scored_at`

#### Scenario: Filtering jobs by salary_status returns exact salary-floor matches and rejects invalid values
- **WHEN** a client calls `GET /api/v1/jobs?salary_status=meets_floor` or `GET /api/v1/jobs?salary_status=unlisted`
- **THEN** the response MUST return only jobs for the active user with that `salary_status` and an accurate `total` pagination count, and calling `GET /api/v1/jobs?salary_status=invalid` MUST return `422 Unprocessable Entity`

#### Scenario: Filtering jobs by workplace_type returns exact matches and rejects invalid values
- **WHEN** a client calls `GET /api/v1/jobs?workplace_type=remote` or `workplace_type=hybrid`
- **THEN** the response MUST return only jobs for the active user with that `workplace_type` and an accurate `total` pagination count, and calling `GET /api/v1/jobs?workplace_type=invalid` MUST return `422 Unprocessable Entity`

#### Scenario: Job summary and detail responses expose user-scoped tailored_resume_count and applied_tailor_session_id
- **WHEN** user A completes 2 tailor sessions for a job and links session 2 as `applied_tailor_session_id`, while user B has 0 tailor sessions for the same shared job
- **THEN** `GET /api/v1/jobs` and `GET /api/v1/jobs/{id}` for user A MUST report `tailored_resume_count == 2` and `applied_tailor_session_id == <session_2_id>`, while user B sees `tailored_resume_count == 0` and `applied_tailor_session_id == null`

#### Scenario: Posted-date sort places newest dated jobs first and undated jobs at the top
- **WHEN** a client calls `GET /api/v1/jobs?sort=posted_desc&limit=2&offset=0` and page 2 with `offset=2`
- **THEN** the response MUST order all jobs by `posted_at` descending with `posted_at == null` jobs placed before every dated job, break ties by `first_seen_at` descending then `id` ascending, keep an accurate `total`, and return stable non-overlapping pages

#### Scenario: Default and invalid sort parameters behave deterministically
- **WHEN** a client omits `sort`, passes `sort=score`, or passes `sort=invalid` to `GET /api/v1/jobs`
- **THEN** omitted and `score` MUST keep `pre_score` descending then `last_seen_at` descending, and `sort=invalid` MUST return `422 Unprocessable Entity`

#### Scenario: Job payloads expose normalized posted_at alongside raw posted_date
- **WHEN** `GET /api/v1/jobs` or `GET /api/v1/jobs/{id}` returns jobs with a parsed date and jobs without one
- **THEN** each payload MUST include `posted_at` as an ISO-8601 UTC timestamp or `null`, and MUST keep the raw `posted_date` string unchanged

## ADDED Requirements

### Requirement: Bulk Dismiss Scored Jobs by Filter Scope
The API SHALL expose `POST /api/v1/jobs/dismiss-bulk` accepting the filter parameters of `GET /api/v1/jobs` (no pagination). For the active user only, it SHALL set `triage_status` to `"dismissed"` and record `status_updated_at` on every matching job currently in `scored` state, leaving saved and applied jobs untouched, and return the count of dismissed jobs.

#### Scenario: Dismissing a tab scope updates every matching scored job across all pages
- **WHEN** the active user has 318 `scored` Amber Flare jobs across multiple pages and calls `POST /api/v1/jobs/dismiss-bulk?flare=amber&triage_status=scored`
- **THEN** the response MUST be `200 OK` with `{"dismissed": 318}`, every matching `scored` row MUST now have `triage_status == "dismissed"` with non-null `status_updated_at`, and `GET /api/v1/jobs?flare=amber&triage_status=scored` MUST return `total == 0`

#### Scenario: Active filters narrow the bulk dismiss scope and other users stay untouched
- **WHEN** a client calls `POST /api/v1/jobs/dismiss-bulk?flare=green&triage_status=scored&company_id=apple` while another company has matching green scored jobs and another user has states for the same jobs
- **THEN** only the active user's `scored` green Apple jobs MUST be dismissed, while other companies' jobs and all other users' states MUST remain unchanged

#### Scenario: Saved and applied jobs are never bulk dismissed
- **WHEN** a bulk dismiss request matches jobs whose `triage_status` is `saved` or `applied`
- **THEN** those rows MUST keep their status, and `dismissed` MUST count only rows that were `scored`

#### Scenario: Repeating the same bulk dismiss is idempotent
- **WHEN** the same `POST /api/v1/jobs/dismiss-bulk` request is sent again after all matching scored jobs are dismissed
- **THEN** the response MUST be `200 OK` with `{"dismissed": 0}` and no row state changes

#### Scenario: Unscoped or invalid bulk dismiss requests are rejected
- **WHEN** a client calls `POST /api/v1/jobs/dismiss-bulk` with no filter parameters, or with an invalid `salary_status` or `workplace_type` value
- **THEN** the unscoped request MUST return `400 Bad Request` with zero rows changed, and invalid enum filters MUST return `422 Unprocessable Entity`
