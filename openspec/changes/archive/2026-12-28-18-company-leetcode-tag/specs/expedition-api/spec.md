# Spec Delta

## ADDED Requirements

### Requirement: Company LeetCode Interview Flag and Pre-Tagged Defaults
The shared `companies` catalog SHALL store a non-null boolean `requires_leetcode` flag (defaulting to `false`), expose it on company management API payloads (`GET /api/v1/companies`, `POST /api/v1/companies`, and `PATCH /api/v1/companies/{id}`), and pre-tag researched Tier 1 and Tier 2 LeetCode-gating employers without overwriting existing user edits.

#### Scenario: Creating and updating companies persists requires_leetcode
- **WHEN** a client sends `POST /api/v1/companies` omitting `requires_leetcode` and another request with `requires_leetcode: true`, then sends `PATCH /api/v1/companies/{id}` with `requires_leetcode: false`
- **THEN** the first company MUST persist and return `requires_leetcode: false`, the second MUST persist and return `requires_leetcode: true`, and the `PATCH` update MUST return `200 OK` with `requires_leetcode: false` persisted on subsequent `GET /api/v1/companies` calls

#### Scenario: Migration adds requires_leetcode and performs one-time backfill safely
- **WHEN** Alembic upgrades an existing database lacking `companies.requires_leetcode` to head
- **THEN** the migration MUST add non-null `requires_leetcode` with server default `false`, set `requires_leetcode = true` for any present company IDs in the 22 researched Tier 1 + Tier 2 set (`amazon`, `apple`, `databricks`, `google`, `meta`, `microsoft`, `oracle`, `snap`, `uber`, `arista`, `broadcom`, `cisco`, `crowdstrike`, `datadog`, `fortinet`, `netskope`, `nvidia`, `paloaltonetworks`, `purestorage`, `qualcomm`, `samsung`, `zscaler`), and safely skip IDs absent from the table without failing

#### Scenario: Re-running seeding or migrations never overwrites manual toggles
- **WHEN** a user has toggled a pre-tagged company's `requires_leetcode` to `false` (or an untagged company to `true`) and `seed_defaults` runs again or migration checks run against an already-migrated schema
- **THEN** the existing company row's `requires_leetcode` value MUST remain unchanged

#### Scenario: Seed defaults pre-tag Tier 1 and Tier 2 companies on fresh startup
- **WHEN** `seed_defaults` runs against an empty `companies` table using `backend/seed/defaults.json`
- **THEN** every seeded company belonging to the Tier 1 + Tier 2 list present in the seed file MUST be created with `requires_leetcode == true`, and all other seeded companies MUST be created with `requires_leetcode == false`

### Requirement: Job-Level LeetCode Exposure and Query Filtering
Job read and status-update responses (`GET /api/v1/jobs`, `GET /api/v1/jobs/{id}`, and `PATCH /api/v1/jobs/{id}/status`) SHALL expose `requires_leetcode` derived from the job's parent company, and both `GET /api/v1/jobs` and `POST /api/v1/jobs/dismiss-bulk` SHALL accept an optional `requires_leetcode` boolean query filter.

#### Scenario: Job summary and detail payloads reflect parent company requires_leetcode
- **WHEN** a company's `requires_leetcode` flag is `true` and later toggled to `false` via `PATCH /api/v1/companies/{id}`
- **THEN** `GET /api/v1/jobs`, `GET /api/v1/jobs/{id}`, and `PATCH /api/v1/jobs/{id}/status` MUST immediately return `requires_leetcode: true` before the toggle and `requires_leetcode: false` after the toggle without requiring re-ingestion or backfilling the `jobs` table

#### Scenario: Filtering jobs by requires_leetcode returns exact matches and rejects invalid booleans
- **WHEN** a client calls `GET /api/v1/jobs?requires_leetcode=false` or `GET /api/v1/jobs?requires_leetcode=true`
- **THEN** the response MUST return only jobs whose parent company matches that boolean flag with an accurate `total` count, and calling `GET /api/v1/jobs?requires_leetcode=maybe` MUST return `422 Unprocessable Entity`

#### Scenario: Bulk dismiss honors requires_leetcode as a valid filter scope
- **WHEN** the active user has scored Amber jobs from both LeetCode and non-LeetCode companies and calls `POST /api/v1/jobs/dismiss-bulk?requires_leetcode=false` (with or without `flare`/`triage_status` filters)
- **THEN** the endpoint MUST treat `requires_leetcode` as a valid filter (MUST NOT reject as unscoped `400`), dismiss only the active user's `scored` jobs whose parent company has `requires_leetcode == false`, leave LeetCode company jobs untouched, and return `422 Unprocessable Entity` for invalid boolean values

### Requirement: LeetCode Flag Scoring Isolation
The `requires_leetcode` company attribute SHALL remain strictly informational and filterable and SHALL NOT alter Stage-2 deterministic filtering, `GET /api/v1/jobs/pending-batch` payloads, Stage-3 AI scoring prompts or scores, or hard-rule Flare verdicts.

#### Scenario: Toggling requires_leetcode leaves scoring pipeline outputs unchanged
- **WHEN** a job belongs to a company with `requires_leetcode == true` versus `false`
- **THEN** `GET /api/v1/jobs/pending-batch` MUST keep its existing schema without requiring `requires_leetcode`, and Stage-2 pre-filter results, Stage-3 AI scores, and hard-rule Dealbreaker checks MUST behave identically regardless of `requires_leetcode`
