# Design

## Context

`backend/src/outwall/services/dossier.py` owns `parse_experience_yaml()` (`POST /api/v1/dossier/import-yaml`), `dossier_to_response()`, `export_dossier_yaml()`, and `upsert_dossier()`/`append_to_dossier()`. The original local `master_experience.yaml` uses a distinct layout (`contact`, string `guardrails`, `archetypes` mapping, `skills` mapping, `experience` roles with structured bullets and four prose variants, `optional_academic_experience`, `education` with `dates`/`thesis`/`thesis_l1`, and `publications` dicts with `authors`). The earlier export emitted the canonical Dossier format only, so it could not replace the original file.

Existing consumers still rely on flattened `ExperienceHighlight.highlights`/`technologies`, `skills` categories, and `publications: list[str]`, so new structured fields must be additive. Clients are generated from `docs/openapi.json` and drift-checked in CI.

## Goals / Non-Goals

**Goals:**
- Export `master_experience.yaml` in the original layout, with Dossier-only metadata in deterministic trailing extension keys, so it can replace the original local file.
- Preserve every original field (contact from the local gitignored header only, archetype `base_file`/`priority_skills`/`priority_bullets`, bullet ids/tags/facts/4 variants, optional academic roles, education thesis/thesis_l1, publication authors) and all app-added Dossier data.
- Keep export→import round-trip equivalence and deterministic output.
- Never store or commit personal contact data in git, Dossier responses, tests, or source; inject contact only from the local gitignored header at runtime.
- Keep OpenAPI and both generated clients in sync; all tests offline with synthetic data.

**Non-Goals:**
- Writing `master_experience.yaml` on the server filesystem or automatic file sync/merge.
- Including contact PII in Dossier responses, database rows, or LLM payloads.
- Committing real YAML, headers, or `.cloud-attachments/`.
- Changing scoring, tailoring generation, ingestion, territories, or filtering behavior.

## Decisions

### 1. Data Model & Migration Boundary

- **New Dossier columns (`backend/src/outwall/models.py`, Alembic `0008_dossier_original_yaml_fields`):**
  - `optional_academic_experience_json` (`JSON NOT NULL DEFAULT '{}'`).
  - `publication_records_json` (`JSON NOT NULL DEFAULT '[]'`).
  - Migration uses `batch_alter_table` + inspector checks (`sa.JSON`, server defaults `'{}'`/`'[]'`) matching prior migrations and drops both columns in `downgrade()`.
- **Schemas (`backend/src/outwall/schemas.py`):**
  - `RoleArchetype`: additive `key` (defaults to slugified `name` via model validator), `base_file`, `priority_bullets`.
  - `ExperienceBullet { id, tags, facts, variants }`; `ExperienceHighlight` adds `id` and `bullets` while retaining `organization`, `role`, `location`, `period`, `title_variants`, `highlights`, `technologies`.
  - `EducationEntry` adds `thesis`, `thesis_l1`; validator derives `thesis` from legacy `"Thesis: ..."` notes.
  - `PublicationRecord { citation, authors }`; `AcademicRole` and `OptionalAcademicExperience { include_by_default, roles }`.
  - `DossierUpsertRequest`/`DossierResponse` add `publication_records` and `optional_academic_experience`.
  - `CandidateHeaderInput` adds `work_authorization` and `work_authorization_long` (local-only header file).
- **Persistence:** `upsert_dossier()` stores new JSON columns; updates replace `publication_records`/`optional_academic_experience` only when present in `model_fields_set` (same preservation rule as education/publications for JSON PUTs); `dossier_to_response()` validates and returns them.

### 2. Original-Layout YAML Serialization

`export_dossier_yaml(dossier, *, header=None)` builds an ordered dict:

1. `contact` (only when `header` is not None and yields at least one field): `name`, `location`, `phone`, `email`, `linkedin`, optional `github`/`website` when present, `work_authorization` (header value or Dossier work-auth notes fallback), `work_authorization_long`. Values come only from the runtime-injected local header, never hardcoded.
2. `guardrails`: list of rule strings; structured guardrails use `skill` unless a distinct `reason` exists, then `"skill: reason"`.
3. `archetypes`: mapping from `key` (or slugified name with deterministic dedupe suffix) to `{label, base_file?, summary_template?, priority_skills?, priority_bullets?, target_titles?, priority?}`; `priority` is emitted only when it differs from `(idx + 1) * 10`.
4. `skills`: mapping category → item list preserving order and exact strings.
5. `experience`: list entries with `id` (stored or slugified fallback), title variants as `title_<key>` (`title` emitted when no variants or when role differs from the first variant), `company`, `location`, `dates`, `bullets`, and `technologies` only when stored technologies differ from the bullet-tag union. Each bullet emits `{id?, tags, facts, <variant key>: prose...}` in stored order. Legacy/JSON-created highlights with no `bullets` synthesize deterministic `{role_key}_b{n}` bullets with all four variant keys set to each highlight string; `technologies` is then emitted as an extension to preserve exact data.
6. `optional_academic_experience`: `{include_by_default, roles:[{id, title, company, location, dates, bullets}]}`.
7. `education`: `{degree, institution, location?, dates?, thesis?, thesis_l1?, note?}` where `dates` maps from `period`, `thesis` is derived from `thesis` or legacy `"Thesis: ..."` note, and `note` is emitted only when it is not derived from `thesis`.
8. `publications`: list of `{citation}`/`{citation, authors}` from `publication_records`, falling back to `publications` strings as `{citation}` for legacy rows.
9. Extension keys in fixed order: `headline`, `summary`, `work_authorization`, `verified_facts`, `non_experience_guardrails`, `years_of_experience`, `yoe_green_max_overage`, `yoe_amber_max_overage`.

Serialization stays deterministic via `yaml.safe_dump(payload, sort_keys=False, allow_unicode=True, default_flow_style=False)` in memory.

### 3. Local Header Injection & Privacy Boundary

- Import route keeps extracting contact before PII stripping and saving `data/resumes/<user_id>_header.json` via `save_local_candidate_header()`; extraction now includes `work_authorization`/`work_authorization_long`.
- Export route loads the local header read-only via `load_local_candidate_header(user_id, get_settings().tailor_output_dir)` and passes it to `export_dossier_yaml(dossier, header=header)`. The route never writes files, and tests verify header bytes are unchanged.
- Direct serializer calls without `header` omit `contact` entirely. Dossier responses and database rows never contain contact PII; all tests use synthetic values; `.cloud-attachments/` is gitignored.

### 4. Import Parsing & Round-Trip Fidelity

- `_parse_archetypes()` reads mapping keys into `key`, `base_file`, and `priority_bullets`, and uses a comma-preserving list helper for `priority_skills`/`target_titles`.
- `_parse_experience_bullets()` returns primary bullet texts, tags, verified facts, and `ExperienceBullet` records with ids/tags/facts/variants; highlight parsing stores `id`, `bullets`, and derives `highlights`/`technologies` for backward compatibility.
- `_parse_skill_items()` preserves commas inside discrete skill list entries while still flattening legacy flat strings; tags and guardrail keywords use the same comma-preserving helper.
- `_parse_education()` reads `dates`, `thesis`, and `thesis_l1`, keeping the legacy `"Thesis: ..."` note behavior.
- `_parse_publication_records()` returns both citation strings and `PublicationRecord` records (joining list authors with `", "` and preserving string authors); `_parse_optional_academic_experience()` parses the original academic roles.
- `_parse_work_authorization()` string parsing recognizes TN eligibility wording (`TN visa`, `TN status`, `TN Eligible`) in addition to existing rules; explicit structured flag handling is unchanged.
- `verified_facts` top-level extension plus bullet facts dedupe by statement with top-level metadata preferred, preserving exported fact order.

### 5. OpenAPI & Multi-Client Pass-Through

- Regenerate `docs/openapi.json`, `web/src/api/generated.ts`, and Apple generated Swift types/operations from the updated schemas (`make openapi web-types apple-types`).
- Web `dossierToDraft()` copies `publication_records` and `optional_academic_experience` from the loaded Dossier into the PUT draft, preserving them on save.
- Apple `DossierViewModel` stores `publicationRecords`/`optionalAcademicExperience` from responses and includes them in `DossierUpsertRequest`.
- Existing export endpoints/UI actions remain intact; Web fixture and Apple tests use synthetic data.

## Failure Modes & Idempotency

- **No Dossier:** `GET /api/v1/dossier/export-yaml` returns `404` and writes nothing.
- **Missing/bad header file:** `load_local_candidate_header()` returns `None`; export omits `contact` without failing.
- **Determinism:** Repeated exports of unchanged data return byte-identical YAML; synthetic bullet/role ids and slugified archetype keys are deterministic.
- **Legacy rows:** Dossiers created before the new fields export valid original layout using fallbacks (slug keys, synthesized bullets, publication strings, thesis derived from note); after the user re-imports the original YAML once under the new code, all original fields and header work-auth strings are populated.
- **Malformed YAML:** Import still returns `422` without modifying the Dossier; PII stripping runs before parsing.
- **Client save preservation:** Web/Apple drafts include the new fields so `PUT` does not clear stored `publication_records` or `optional_academic_experience`.

## Risks / Trade-offs

- **Duplicate metadata:** Exported YAML includes both original `guardrails`/`archetypes`/`skills`/`experience`/`education`/`publications` and trailing extension keys. Original tooling reads the original sections; Outwall re-import prefers structured extensions for lossless fidelity. External edits to derived `guardrails` while extension data exists are not merged.
- **Legacy JSON-created highlights:** Export synthesizes deterministic bullets/ids (and a `technologies` extension when needed); re-import produces structured bullets, which is a compatible schema enrichment rather than an exact old-shape match.
- **Comma preservation scope:** Commas inside discrete list items are preserved; flattening legacy single-string values (`"C++, Python"`) still splits at depth-zero commas.
- **Migration backfill:** Existing Dossier rows get empty `optional_academic_experience_json`/`publication_records_json`; users re-import the original YAML once to populate original-only fields (documented in final notes).
