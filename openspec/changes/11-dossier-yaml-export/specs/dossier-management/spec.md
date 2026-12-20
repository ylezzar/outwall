# Spec Delta

## ADDED Requirements

### Requirement: User-Scoped Dossier YAML Export Endpoint
The API SHALL expose `GET /api/v1/dossier/export-yaml` for the active user, returning `200 OK` with `DossierYamlExportResponse { filename: "master_experience.yaml", yaml_content: str }`, and SHALL return `404 Not Found` when the active user has no configured Dossier. Export MUST be strictly user-scoped and MUST generate YAML in memory without writing files on the server.

#### Scenario: Exporting a configured Dossier returns the canonical filename and YAML content
- **WHEN** an authenticated user with a configured Dossier sends `GET /api/v1/dossier/export-yaml`
- **THEN** the API MUST return `200 OK` with JSON containing `filename == "master_experience.yaml"` and a `yaml_content` string that parses as a valid YAML mapping

#### Scenario: Exporting before Dossier configuration returns 404
- **WHEN** a user who has not configured a Dossier sends `GET /api/v1/dossier/export-yaml`
- **THEN** the API MUST return `404 Not Found` with a clear detail message and MUST NOT create a Dossier row

#### Scenario: Exporting is isolated per user
- **WHEN** user A has a configured Dossier and user B sends `GET /api/v1/dossier/export-yaml`
- **THEN** user B MUST receive `404 Not Found` and user A's exported `yaml_content` MUST never contain user B's data or vice versa

### Requirement: Deterministic Import-Compatible Dossier YAML Serialization
The exported YAML SHALL be deterministic with a fixed canonical top-level key order: `headline`, `summary`, `work_authorization`, `role_archetypes`, `skills`, `experience_highlights`, `verified_facts`, `education`, `publications`, `non_experience_guardrails`, `years_of_experience`, `yoe_green_max_overage`, `yoe_amber_max_overage`. It MUST include exact category names and item strings without re-splitting and MUST omit derived or server-owned fields.

#### Scenario: Exported YAML uses exact canonical keys and omits derived fields
- **WHEN** a client calls `GET /api/v1/dossier/export-yaml` for a Dossier with archetypes, categorized skills, experience highlights, verified facts, education, publications, guardrails, and YoE overrides
- **THEN** the top-level YAML keys MUST appear in canonical order, include only import-compatible fields (`work_authorization` flags/clearances/notes; archetype `name`, `description`, `target_titles`, `key_strengths`, `priority`; skill `category`/`items`; experience `organization`, `role`, `location`, `period`, `title_variants`, `highlights`, `technologies`; fact `category`, `statement`, `tags`, `source`; guardrail `skill`, `keywords`, `reason`, `require_mandatory_context`, `do_not_claim`, `do_not_ask_again`), and MUST NOT contain `id`, `user_id`, `verified_skills`, `effective_years_of_experience`, `source_format`, `created_at`, `updated_at`, or guardrail `added_at`

#### Scenario: Exported YAML contains no local contact PII or header data
- **WHEN** a local candidate header file exists at `data/resumes/<user_id>_header.json` and a user exports their Dossier
- **THEN** `GET /api/v1/dossier/export-yaml` MUST return YAML containing no contact PII fields or header values, and the local header file MUST remain unchanged on disk

### Requirement: Lossless Dossier YAML Export and Import Round-Trip
Importing an exported `master_experience.yaml` SHALL produce a Dossier equivalent to the source Dossier across headline, summary, work authorization, archetypes, skill categories and items, experience highlights, verified facts, education, publications, guardrails, and YoE override/overage values, ignoring regenerated fact ids/timestamps and `source_format`.

#### Scenario: Export then import preserves Dossier content
- **WHEN** a user exports a Dossier that contains categorized skills with parenthesized comma labels, role archetypes, experience highlights with `title_variants`, verified facts, education, publications, guardrails, and YoE overrides, then imports that exact `yaml_content` via `POST /api/v1/dossier/import-yaml`
- **THEN** the resulting Dossier MUST match the source on all listed fields, with `source_format == "yaml"`, identical skill categories and item strings, identical `title_variants`, identical guardrail flags/keywords/reason, and identical `years_of_experience`, `yoe_green_max_overage`, and `yoe_amber_max_overage`

### Requirement: Comma-Preserving Skill String Normalization
YAML skill normalization SHALL split string values on commas only at parenthesis or bracket depth zero, so commas inside `(...)` or `[...]` stay in one skill item while legacy flat comma-separated lists still split into separate items.

#### Scenario: Parenthesized and bracketed commas stay inside one skill item
- **WHEN** YAML provides a skill string such as `"DPDK (mbuf, memif, eventdev/DSW, trace)"` or `"Tools [a, b]"`
- **THEN** the imported Dossier MUST keep that whole string as a single skill item instead of fragmenting it at the inner commas

#### Scenario: Legacy flat comma-separated strings still split and deduplicate
- **WHEN** YAML provides legacy flat `verified_skills` such as `"C++, Python, Go"` or a flat list of strings with commas
- **THEN** the imported Dossier MUST split it into `["C++", "Python", "Go"]` (and equivalent deduplicated items) as before

### Requirement: Categorized Skills Precedence and Title Variants Alias on Import
When YAML contains both categorized `skills` and flat `verified_skills`, import SHALL prefer categorized `skills` so categories survive round-trip and SHALL still populate flattened `verified_skills`; when only `verified_skills` exists, import MUST keep the flat-list fallback. Experience import SHALL accept `title_variants` on experience entries as an alias for `titles` and `title_*` keys.

#### Scenario: Categorized skills win over flat verified_skills
- **WHEN** YAML contains both `skills` categories (`Languages: [C++, Go]`) and a flat `verified_skills` list (`["C++", "Python"]`)
- **THEN** the imported Dossier MUST preserve the categorized `skills` categories and items, and `verified_skills` MUST be the deduplicated union derived from those categories and the flat list

#### Scenario: Flat verified_skills fallback remains when categories are absent
- **WHEN** YAML contains only `verified_skills: ["C++", "Python", "Go"]` without categorized `skills`
- **THEN** the imported Dossier MUST create a `general` skill category with those items and synchronize `verified_skills`

#### Scenario: title_variants round-trip on experience entries
- **WHEN** YAML supplies an experience entry with a `title_variants` mapping (for example `{telecom: "Senior Packet Systems Engineer", systems: "Senior Kernel Engineer"}`)
- **THEN** the imported `ExperienceHighlight.title_variants` MUST preserve those key/value pairs, and `titles` / `title_*` aliases MUST continue to work
