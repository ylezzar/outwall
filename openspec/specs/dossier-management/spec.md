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

### Requirement: User-Scoped Dossier YAML Export Endpoint
The API SHALL expose `GET /api/v1/dossier/export-yaml` for the active user, returning `200 OK` with `DossierYamlExportResponse { filename: "master_experience.yaml", yaml_content: str }`, and SHALL return `404 Not Found` when the active user has no configured Dossier. Export MUST be strictly user-scoped, MUST generate YAML in memory without writing files on the server, and MUST NOT reveal another user's Dossier.

#### Scenario: Exporting a configured Dossier returns the filename and YAML content
- **WHEN** an authenticated user with a configured Dossier sends `GET /api/v1/dossier/export-yaml`
- **THEN** the API MUST return `200 OK` with JSON containing `filename == "master_experience.yaml"` and a `yaml_content` string that parses as a valid YAML mapping

#### Scenario: Exporting before Dossier configuration returns 404
- **WHEN** a user who has not configured a Dossier sends `GET /api/v1/dossier/export-yaml`
- **THEN** the API MUST return `404 Not Found` with a clear detail message and MUST NOT create a Dossier row

#### Scenario: Exporting is isolated per user
- **WHEN** user A has a configured Dossier and user B sends `GET /api/v1/dossier/export-yaml`
- **THEN** user B MUST receive `404 Not Found` and user A's exported `yaml_content` MUST never contain user B's data or vice versa

### Requirement: Original-Layout Master Experience YAML Serialization
The exported YAML SHALL follow the original `master_experience.yaml` layout with deterministic top-level order: original sections first (`contact` when a local header exists, then `guardrails`, `archetypes`, `skills`, `experience`, `optional_academic_experience`, `education`, `publications`), followed by Dossier extension keys. Output MUST be byte-identical for unchanged data and omit server-owned fields.

#### Scenario: Original sections preserve original structure and values
- **WHEN** a Dossier imported from an original-format YAML containing contact, guardrails, archetypes mapping with `label`/`base_file`/`summary_template`/`priority_skills`/`priority_bullets`, skills mapping, experience roles with `id`/title variants/company/location/dates and bullets with `id`/`tags`/`facts`/four prose variants, optional academic roles, education with `dates`/`thesis`/`thesis_l1`, and publications with `citation`/`authors` is exported
- **THEN** the exported YAML MUST contain those original sections in the original order and shapes with matching values (including bullet ids/variants, archetype keys/base_file/priority lists, education thesis fields, publication authors, and untranslated skill strings), with `contact` only when the local header is supplied

#### Scenario: Dossier-only data is preserved in trailing extension keys
- **WHEN** the Dossier contains headline, summary, structured work authorization, app-added verified facts, structured non-experience guardrails, or YoE override/overage values beyond the original sections
- **THEN** the export MUST emit them in deterministic trailing extension keys `headline`, `summary`, `work_authorization`, `verified_facts`, `non_experience_guardrails`, `years_of_experience`, `yoe_green_max_overage`, and `yoe_amber_max_overage` without `added_at` timestamps or fact ids/created timestamps

#### Scenario: Server-owned fields are omitted from exported YAML
- **WHEN** any Dossier is exported
- **THEN** the YAML MUST NOT contain `user_id`, `verified_skills`, `effective_years_of_experience`, `source_format`, `created_at`, `updated_at`, guardrail `added_at`, or fact `id`/`created_at`

#### Scenario: Legacy or JSON-created Dossier still exports valid original layout
- **WHEN** a Dossier has archetypes without stored keys/base files, highlights without structured bullets, education notes instead of thesis fields, or publication strings without records
- **THEN** export MUST synthesize deterministic slugified archetype keys, deterministic bullet ids with four prose variants, derived thesis fields, and `{citation}` publication entries while preserving existing highlight text and technologies

### Requirement: Local Contact Header Injection Without Committing PII
Export YAML `contact` values SHALL come only from the local gitignored header file (`data/resumes/<user_id>_header.json`) loaded read-only at request time (or the Dossier work-authorization notes fallback for `work_authorization`). The header file MUST remain unchanged on export, Dossier API responses and database rows MUST NOT contain contact PII, and imports MUST continue saving extracted contact fields including `work_authorization` and `work_authorization_long` to that local file.

#### Scenario: Export includes contact from the local header file
- **WHEN** a user imported YAML with a `contact` block (name, location, phone, email, linkedin, work_authorization, work_authorization_long) and calls `GET /api/v1/dossier/export-yaml`
- **THEN** the exported YAML MUST include a top-level `contact` block with those values in original key order, the Dossier response MUST exclude them, and the local header file bytes MUST be unchanged by export

#### Scenario: Export without a local header omits contact
- **WHEN** a user has a Dossier created via JSON `PUT` and no local header file exists
- **THEN** `export_dossier_yaml()` MUST omit the `contact` key, MUST NOT create a header file, and MUST contain no email or phone fields

### Requirement: Structured Dossier Fields and Migration for Original Content
The Dossier schema and database SHALL store original-layout fields for archetypes, structured experience bullets, education thesis fields, publication records, and optional academic experience. Alembic migration `0008_dossier_original_yaml_fields` SHALL add the new Dossier JSON columns with upgrade/downgrade support, and generated clients SHALL stay in sync.

#### Scenario: Structured schema fields are exposed on Dossier models
- **WHEN** the API schema is inspected
- **THEN** `RoleArchetype` MUST have `key`, `base_file`, and `priority_bullets`; `ExperienceHighlight` MUST have `id` and `bullets` (`ExperienceBullet{id, tags, facts, variants}`); `EducationEntry` MUST have `thesis` and `thesis_l1`; and the Dossier MUST expose `publication_records` (`PublicationRecord{citation, authors}`) and `optional_academic_experience` (`include_by_default`, roles with `id`, `title`, `company`, `location`, `dates`, `bullets`)

#### Scenario: Migration upgrades and downgrades new Dossier columns
- **WHEN** Alembic upgrades a database to head and later downgrades past `0008_dossier_original_yaml_fields`
- **THEN** `optional_academic_experience_json` and `publication_records_json` MUST exist after upgrade, MUST be added safely when already pre-created, and MUST be dropped by downgrade

#### Scenario: Structured Dossier fields round-trip through Dossier responses and PUT
- **WHEN** a Dossier is imported or created with archetype keys/base files/priority bullets, structured bullets and variants, education thesis fields, publication records with authors, and optional academic roles
- **THEN** `GET /api/v1/dossier` MUST return those fields, and a `PUT` that includes them MUST persist them without clearing them on subsequent saves

### Requirement: Lossless Original-Format Export and Import Round-Trip
Importing an exported `master_experience.yaml` SHALL produce a Dossier equivalent to the source across original sections and Dossier extension fields, ignoring regenerated fact ids/timestamps and `source_format`.

#### Scenario: Importing an exported original-format YAML preserves all content
- **WHEN** a user imports an original-layout YAML, exports it, and posts that exact `yaml_content` to `POST /api/v1/dossier/import-yaml`
- **THEN** the resulting Dossier MUST match the first import on headline, summary, work authorization flags, archetypes (key, name, description, base_file, target_titles, key_strengths, priority_bullets, priority), skills categories/items, experience highlights with ids/title variants/bullets/variants/tags/technologies, verified facts, optional academic experience, education (period, thesis, thesis_l1, note), publications and publication records, guardrails (flags/keywords/reason), and YoE override/overage values, with `source_format == "yaml"`

#### Scenario: Export then import preserves JSON-created Dossier content
- **WHEN** a Dossier created via `PUT` with categorized skills containing parenthesized commas, title variants, highlights, verified facts, guardrail flags, and YoE overrides is exported and re-imported
- **THEN** headline, summary, work authorization flags, archetypes, skills, highlight text/title variants/technologies, education, publications, guardrails, and YoE values MUST match, with deterministic synthesized bullet ids/variants added for legacy highlights

### Requirement: Comma-Preserving List and Skill Normalization
YAML import SHALL split string values on commas only at parenthesis or bracket depth zero, and MUST preserve commas inside discrete list items for skills, archetype `priority_skills`/`target_titles`, bullet tags, and guardrail keywords while legacy flat comma-separated strings still split and deduplicate.

#### Scenario: Commas inside discrete list items stay intact
- **WHEN** YAML provides skill items such as `"DPDK (mbuf, memif, eventdev/DSW, trace)"`, archetype priority skill `"Systems, networking and standards"`, or guardrail keywords containing commas
- **THEN** the imported Dossier MUST keep each list element as one string instead of fragmenting it at the inner commas

#### Scenario: Legacy flat comma-separated strings still split and deduplicate
- **WHEN** YAML provides legacy flat `verified_skills` such as `"C++, Python, Go"` or a flat list of strings with commas
- **THEN** the imported Dossier MUST split it into `["C++", "Python", "Go"]` (and equivalent deduplicated items) as before

### Requirement: Categorized Skills Precedence, Title Variants Alias and String Work-Authorization Parsing
When YAML contains both categorized `skills` and flat `verified_skills`, import SHALL prefer categorized `skills` and still populate flattened `verified_skills`; when only `verified_skills` exists, the flat fallback MUST remain. Experience import SHALL accept `title_variants` on experience entries as an alias for `titles` and `title_*` keys. String work-authorization parsing SHALL recognize TN eligibility (`TN Eligible`, `TN status`, `TN visa`) for US work authorization.

#### Scenario: Categorized skills win over flat verified_skills
- **WHEN** YAML contains both `skills` categories (`Languages: [C++, Go]`) and a flat `verified_skills` list (`["C++", "Python"]`)
- **THEN** the imported Dossier MUST preserve categorized `skills` and derive `verified_skills` as the deduplicated union of both

#### Scenario: Flat verified_skills fallback remains when categories are absent
- **WHEN** YAML contains only `verified_skills: ["C++", "Python", "Go"]` without categorized `skills`
- **THEN** the imported Dossier MUST create a `general` skill category with those items and synchronize `verified_skills`

#### Scenario: title_variants and TN eligibility round-trip
- **WHEN** YAML supplies an experience entry with `title_variants` and a contact `work_authorization` string such as `"Canadian Citizen (TN Eligible)"`
- **THEN** `ExperienceHighlight.title_variants` MUST preserve those key/value pairs (with `titles`/`title_*` aliases still working), and `WorkAuthorization` MUST mark Canadian citizenship, Canada work authorization, and US work authorization consistent with TN eligibility while storing notes verbatim
