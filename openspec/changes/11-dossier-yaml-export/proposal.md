# Proposal

## Why

`master_experience.yaml` is the local source of truth for the candidate's experience, but the Outwall Dossier also holds newer structured data added through the app (Tailoring Studio gap confirmations, `PATCH` skill/fact/guardrail appends, Dossier UI edits, and cleanup of broken skill fragments). The earlier canonical export omitted parts of the original file (contact block, optional academic experience, per-archetype bullet variants, archetype `base_file`/`priority_bullets`, bullet ids, publication authors, education `thesis_l1`, and long work authorization), so it could not replace the original `master_experience.yaml`.

The candidate needs a one-click export of the latest Dossier that matches the original `master_experience.yaml` layout and can completely replace that file, while preserving app-added Dossier data, round-tripping losslessly, and keeping personal contact data out of git and source code.

## What Changes

Extend **11-dossier-yaml-export** — a full-stack slice with a Dossier schema migration — so the exported `master_experience.yaml` uses the original layout and carries every original field plus Dossier-only extension keys, across API, Web/PWA, and Apple clients.

**In Scope:**
- **Original-Layout Dossier YAML Export (`backend/src/outwall/services/dossier.py`):**
  - Emit the original top-level sections first in order: `contact` (only when a local-only header is supplied at runtime), `guardrails` (rule strings), `archetypes` (mapping slug → `label`, `base_file`, `summary_template`, `priority_skills`, `priority_bullets`), `skills` (category mapping → item list), `experience` (list of `{id, title_telecom/title_systems or title, company, location, dates, bullets}` where bullets carry `{id, tags, facts, telecom, systems_networking, sdn_management, l1_cloud_ran}`), `optional_academic_experience` (`{include_by_default, roles}`), `education` (`degree`, `institution`, `location`, `dates`, `thesis`, `thesis_l1`), and `publications` (`{citation, authors}`).
  - Append Dossier-only data as deterministic extension keys after the original sections: `headline`, `summary`, `work_authorization` (all flags, clearances, notes), `verified_facts`, `non_experience_guardrails` (structured guardrails), `years_of_experience`, `yoe_green_max_overage`, `yoe_amber_max_overage`.
  - Keep deterministic `yaml.safe_dump(..., sort_keys=False, allow_unicode=True, default_flow_style=False)` output and omit server-owned fields (`user_id`, `verified_skills`, `effective_years_of_experience`, `source_format`, `created_at`, `updated_at`, guardrail `added_at`, fact `id`/`created_at`).
  - Preserve commas inside discrete skill items, archetype list items, tags, and guardrail keywords. Synthesize deterministic bullet ids/variants and `technologies` extension fields only when legacy/JSON-created highlights lack structured bullet data.
  - Never hardcode personal data in source, tests, or commits.
- **Local Contact Header Injection (`backend/src/outwall/api/routes_dossier.py`, `schemas.py`, `tailoring/compiler.py`):**
  - Extend `CandidateHeaderInput` with `work_authorization` and `work_authorization_long`; `extract_candidate_header_from_yaml()` captures both from the `contact` block and the existing local import flow saves them to the gitignored `data/resumes/<user_id>_header.json`.
  - `GET /api/v1/dossier/export-yaml` loads that local header at runtime via `load_local_candidate_header()` and passes it to `export_dossier_yaml(dossier, header=...)`; the route never writes files, and the header remains unchanged on disk.
  - Exported `contact` values come only from the local header (with a `work_authorization` notes fallback from the Dossier); Dossier responses never include contact PII; no header or real YAML is committed.
- **Structured Dossier Fields, Migration & Parser Fidelity (`backend/src/outwall/schemas.py`, `models.py`, `services/dossier.py`, Alembic `0008_dossier_original_yaml_fields`):**
  - `RoleArchetype`: add `key`, `base_file`, `priority_bullets`, default `key` from slugified name, and parse archetype mapping keys plus comma-preserving `priority_skills`/`target_titles` list items.
  - `ExperienceHighlight`/`ExperienceBullet`: add `id` and structured `bullets` (`id`, `tags`, `facts`, `variants`) while keeping `highlights` and `technologies` derived for existing tailoring/UI consumers.
  - `EducationEntry`: add `thesis` and `thesis_l1`; derive `thesis` from `"Thesis: ..."` notes for legacy rows and export `dates`/`thesis`/`thesis_l1` (emit `note` only when not thesis-derived).
  - Add `PublicationRecord { citation, authors }` plus Dossier `publication_records` alongside `publications: list[str]`; parse original dict publications into both and export dicts.
  - Add `OptionalAcademicExperience` / `AcademicRole` models and Dossier `optional_academic_experience`; parse and export original roles with ids, dates, and bullets.
  - Add Alembic migration `0008_dossier_original_yaml_fields` adding `optional_academic_experience_json` and `publication_records_json` JSON columns; update `upsert_dossier()`, `dossier_to_response()`, and `parse_experience_yaml()`.
  - Recognize TN eligibility wording (`TN Eligible`, `TN status`, `TN visa`) in string work-authorization parsing while honoring explicit structured flags.
- **OpenAPI 3.1 Contract & Multi-Client Sync:**
  - Regenerate `docs/openapi.json`, `web/src/api/generated.ts`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPITypes.swift`, and `OpenAPIOperations.swift` with zero drift.
- **Web/PWA Dossier Preservation (`web/src/features/dossier/DossierPage.tsx`, fixtures/tests):**
  - `dossierToDraft()` carries `publication_records` and `optional_academic_experience` from the loaded Dossier into the `PUT` payload so saving in the UI does not wipe them; keep the existing `Export Master YAML` download flow.
- **Apple Native SwiftUI Preservation (`DossierViewModel.swift`, tests):**
  - Carry `publicationRecords` and `optionalAcademicExperience` through load and `PUT` save so native saves do not wipe them; keep the export action.
- **Offline Verification & CI Coverage:**
  - Backend pytest: synthetic original-layout YAML import/export matches original keys/values (contact, guardrails, archetypes mapping with comma item, skills mapping, experience ids/variants/tags/facts, optional academic, education thesis/thesis_l1, publications authors); export with local header includes contact from the header file without writing it; export without header omits contact; export→import round-trip equivalence; legacy JSON-created Dossier exports valid original layout with deterministic synthetic bullets; `404`/user isolation; migration 0008 upgrade/downgrade; no contact PII in Dossier responses or encoder output without header.
  - Web Vitest/Playwright and Apple Swift Testing updates for new field pass-through and export behavior.
- **Repository Safety:** add `.cloud-attachments/` to `.gitignore`; all tests use synthetic data only.

**Out of Scope:**
- Committing any real `master_experience.yaml`, local header file, or cloud attachment into git.
- Server-side writes to `master_experience.yaml`, filesystem watching, automatic sync, or three-way merge/conflict resolution.
- Including contact PII in Dossier API responses, the database, or LLM prompts.
- Changes to scoring, tailoring generation, ATS ingestion, territories, or filtering beyond keeping existing consumers compatible.

## Capabilities

### New Capabilities
<!-- None: extends existing dossier, Web, and Apple parity capabilities. -->

### Modified Capabilities
- `dossier-management`: Export `master_experience.yaml` in the original layout with local header contact injection, extension keys for Dossier-only data, structured Dossier models/migration, parser fidelity, lossless round-trip, and comma-preserving list normalization.
- `scout-hq-web-app`: Preserve `publication_records` and `optional_academic_experience` across Dossier UI saves while keeping the export download flow.
- `apple-scout-hq-parity`: Preserve `publicationRecords` and `optionalAcademicExperience` across native Dossier load/save while keeping the export action.

## Impact

- **Backend:** `backend/src/outwall/schemas.py`, `models.py`, `services/dossier.py`, `api/routes_dossier.py`, `backend/alembic/versions/0008_dossier_original_yaml_fields.py`.
- **OpenAPI & Generated Clients:** `docs/openapi.json`, `web/src/api/generated.ts`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPITypes.swift`, `OpenAPIOperations.swift`.
- **Clients:** `web/src/features/dossier/DossierPage.tsx`, `web/src/test/fixtures.ts`, `web/src/features/dossier/DossierPage.test.tsx`, `apple/Packages/OutwallKit/Sources/OutwallCore/DossierViewModel.swift`, `apple/Packages/OutwallKit/Tests/OutwallKitTests/ScoutHQParityTests.swift`.
- **Offline Test Suites:** `backend/tests/test_dossier.py`, `backend/tests/test_scoring_api.py`, `backend/tests/test_schema_and_seed.py`.
- **Database:** migration `0008_dossier_original_yaml_fields` adds `dossiers.optional_academic_experience_json` and `dossiers.publication_records_json`; existing local Dossiers must re-import the original YAML once under the new code to populate original-only fields and header work-authorization strings.
- **Repository Hygiene:** `.gitignore` ignores `.cloud-attachments/`; no personal contact data is committed.
