# dossier-management Specification

## Purpose

Manage per-user candidate dossiers—storing role archetypes, verified skills, work authorization, experience highlights, and hard non-experience guardrails—and support runtime import from local experience YAML files without exposing personal contact PII or committing private resumes to source control.

## Requirements

### Requirement: User-Scoped Dossier Persistence and CRUD
The system SHALL store one dossier per user (`user_id` FK) with `headline`, `summary`, `work_authorization`, `role_archetypes`, categorized `skills`, `verified_skills`, `experience_highlights`, `verified_facts`, `non_experience_guardrails` (`do_not_claim` / `do_not_ask_again`), optional `years_of_experience`, `yoe_green_max_overage`/`yoe_amber_max_overage` (defaults `2`/`4`), and computed `effective_years_of_experience`, exposing `GET`, `PUT`, and `PATCH /api/v1/dossier`.

#### Scenario: Fetching dossier before configuration returns 404
- **WHEN** a client sends `GET /api/v1/dossier` for a user who has not configured a dossier yet
- **THEN** the API MUST return `404 Not Found` with a clear message indicating no dossier exists for the user

#### Scenario: Creating and updating a dossier via PUT is idempotent per user
- **WHEN** a client sends `PUT /api/v1/dossier` with role archetypes, verified skills, work authorization, experience guardrails, and non-experience guardrails, and later sends another `PUT /api/v1/dossier` with updated fields
- **THEN** the API MUST return `200 OK` on both requests, persist a single updated dossier row for that user without creating duplicates, and return the latest state on subsequent `GET /api/v1/dossier` calls

#### Scenario: Dossiers are strictly isolated across users
- **WHEN** user A saves a dossier and user B queries `GET /api/v1/dossier`
- **THEN** user B MUST NOT receive user A's dossier data

#### Scenario: Incrementally appending skills, guardrails, and verified facts via PATCH preserves existing entries
- **WHEN** a client sends `PATCH /api/v1/dossier` with new categorized `skills`, `non_experience_guardrails` (`do_not_claim`, `do_not_ask_again`), `verified_facts`, or `experience_highlights`
- **THEN** the API MUST merge and deduplicate the new entries into the existing dossier without overwriting prior categories, facts, guardrails, or experience guardrail thresholds, keep `verified_skills` synchronized, and reject an empty append payload with `422 Unprocessable Content`

### Requirement: Experience Level Calculation and Half-Up Rounding
The system SHALL compute read-only `effective_years_of_experience` (`int | None`) using standard half-up rounding from the explicit `years_of_experience` override when provided, or otherwise from merged non-overlapping month spans parsed across `experience_highlights[].period`, while validating numeric bounds on experience and overage fields.

#### Scenario: Explicit decimal YoE rounds half-up
- **WHEN** a user saves a dossier with `years_of_experience` set to `5.75`, `5.5`, or `5.4`
- **THEN** `GET` and `PUT /api/v1/dossier` MUST preserve the stored decimal `years_of_experience` and return `effective_years_of_experience` equal to `6`, `6`, and `5` respectively

#### Scenario: Missing explicit YoE auto-computes from merged non-overlapping periods
- **WHEN** a user saves a dossier with `years_of_experience: null` and `experience_highlights` containing `Mar 2020 – Oct 2021` and `Oct 2021 – Dec 2025`
- **THEN** the merged span MUST total 69 non-overlapping months (`5.75` years) and return `effective_years_of_experience == 6`

#### Scenario: Dossier with no explicit YoE and no parseable periods returns null
- **WHEN** a user saves a dossier with `years_of_experience: null` and empty or unparseable `experience_highlights[].period` values
- **THEN** the API MUST return `effective_years_of_experience: null` without failing

#### Scenario: Invalid overage bounds are rejected with 422
- **WHEN** a client submits `yoe_amber_max_overage < yoe_green_max_overage`, negative overage values, `yoe_green_max_overage > 20`, `yoe_amber_max_overage > 30`, or `years_of_experience` outside `0..60` to `PUT /api/v1/dossier` or `POST /api/v1/dossier/import-yaml`
- **THEN** the API MUST return `422 Unprocessable Entity` without modifying the persisted dossier

#### Scenario: Runtime YAML import accepts optional YoE fields and preserves existing custom tolerances
- **WHEN** a user imports YAML containing `years_of_experience` (or `yoe`), `yoe_green_max_overage`, and `yoe_amber_max_overage`, versus re-importing YAML that omits those optional overage keys after customizing them
- **THEN** explicit YAML values MUST be persisted and reflected in `effective_years_of_experience`, while omitted overage keys MUST default to `2` and `4` on initial import and preserve the user's existing customized overages on re-import

### Requirement: Runtime YAML Experience Import with PII Stripping
The system SHALL expose `POST /api/v1/dossier/import-yaml` accepting raw YAML text at runtime (such as a local `master_experience.yaml`), parsing it safely into the user's dossier (`role_archetypes`, flattened/deduplicated `verified_skills`, `work_authorization`, `experience_highlights`, and `non_experience_guardrails`), stripping personal contact PII fields before persistence, and never reading arbitrary server filesystem paths from API requests or storing personal experience YAML files in git.

#### Scenario: Valid experience YAML imports structured profile and strips contact PII
- **WHEN** a client posts `yaml_content` containing `headline`, `work_authorization`, `role_archetypes`, categorized `skills`, `experience`, and `non_experience_guardrails` alongside personal contact fields (`email`, `phone`, `address`, `ssn`, `date_of_birth`, `contact`, `personal_info`) to `POST /api/v1/dossier/import-yaml`
- **THEN** the API MUST return `200 OK` with the normalized dossier (`source_format = "yaml"`), flatten and deduplicate skills, preserve archetypes and guardrails, and exclude all personal contact PII fields from the persisted dossier and response

#### Scenario: Malformed or non-mapping YAML is rejected
- **WHEN** a client sends invalid YAML syntax or a top-level YAML list/scalar to `POST /api/v1/dossier/import-yaml`
- **THEN** the API MUST return `422 Unprocessable Entity` with a validation error without modifying any existing dossier

#### Scenario: Personal experience YAML files are excluded from source control
- **WHEN** a user places a local experience YAML file (such as `master_experience.yaml`) in the repository tree for runtime import
- **THEN** `.gitignore` patterns MUST exclude personal experience and resume YAML files so they are never tracked by git
