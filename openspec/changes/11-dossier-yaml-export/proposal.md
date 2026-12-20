# Proposal

## Why

`master_experience.yaml` is the local source of truth for the candidate's experience, but the Outwall Dossier now holds newer structured data added through the app (Tailoring Studio gap confirmations, `PATCH` skill/fact/guardrail appends, Dossier UI edits, and cleanup of broken skill fragments). Today there is no export path, so a future import overwrites app-added changes and can undo fixes. In particular, the YAML importer splits every skill string on commas, which fragments labels such as `DPDK (mbuf, memif, eventdev/DSW, trace)` unless the YAML avoids commas.

The candidate needs a one-click export of the latest Dossier as an importable `master_experience.yaml`, plus a lossless import round-trip.

## What Changes

Introduce **11-dossier-yaml-export** — a full-stack, no-migration slice that lets the user export the current Dossier as `master_experience.yaml` and guarantees that the exported YAML re-imports to an equivalent Dossier across API, Web/PWA, and Apple clients.

**In Scope:**
- **Dossier YAML Export Service (`backend/src/outwall/services/dossier.py`):**
  - Add deterministic `export_dossier_yaml(dossier: Dossier) -> str` using `yaml.safe_dump(..., sort_keys=False, allow_unicode=True, default_flow_style=False)` with a fixed canonical key order.
  - Emit import-compatible fields only: `headline`, `summary`, `work_authorization` (all flags, clearances, notes), `role_archetypes` (`name`, `description`, `target_titles`, `key_strengths`, `priority`), categorized `skills` (exact category names and item strings, no re-splitting), `experience_highlights` (`organization`, `role`, `location`, `period`, `title_variants`, `highlights`, `technologies`), `verified_facts` (`category`, `statement`, `tags`, `source`), `education`, `publications`, `non_experience_guardrails` (`skill`, `keywords`, `reason`, `require_mandatory_context`, `do_not_claim`, `do_not_ask_again`), `years_of_experience`, `yoe_green_max_overage`, `yoe_amber_max_overage`.
  - Omit derived and server-owned fields: `id`, `user_id`, `verified_skills` (derived from `skills`), `effective_years_of_experience`, `source_format`, `created_at`, `updated_at`, and guardrail `added_at`.
  - Never write files on the server; generate the YAML in memory only.
- **Export API Endpoint (`backend/src/outwall/api/routes_dossier.py`, `backend/src/outwall/schemas.py`):**
  - Add `GET /api/v1/dossier/export-yaml` returning `200 OK` with `DossierYamlExportResponse { filename: "master_experience.yaml", yaml_content: str }` for the active user.
  - Return `404 Not Found` when the active user has no configured Dossier.
  - Keep strict per-user isolation: user A can never export user B's Dossier.
- **Lossless Round-Trip Import Fixes (`backend/src/outwall/services/dossier.py`):**
  - Make comma splitting parenthesis-aware in `_flatten_strings` so commas inside `(...)` or `[...]` stay in one skill item while legacy flat lists such as `"C++, Python, Go"` still split correctly.
  - When both `skills` (categorized) and `verified_skills` (flat) exist in YAML, prefer categorized `skills` so categories are preserved on round-trip; keep flat-list fallback when only `verified_skills` exists.
  - Accept `title_variants` on experience entries as an alias for `titles` / `title_*` so role title variants round-trip without loss.
  - Guarantee round-trip equivalence: importing an exported YAML produces the same headline, summary, work authorization, archetypes, skill categories/items, experience highlights, verified facts, education, publications, guardrails, and YoE override/overage values as the source Dossier (ignoring regenerated fact ids/timestamps and `source_format = "yaml"`).
  - Export contains no local contact PII; the existing local header file (`data/resumes/<user_id>_header.json`) stays untouched and is not returned by the export endpoint.
- **OpenAPI 3.1 Contract & Multi-Client Sync:**
  - Export updated `docs/openapi.json` and regenerate `web/src/api/generated.ts`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPITypes.swift`, and `OpenAPIOperations.swift` with zero drift.
- **Web/PWA Dossier UI (`web/src/features/dossier/DossierPage.tsx`, API client/queries):**
  - Add an `Export Master YAML` button in the Dossier view (next to the runtime YAML import card) that calls the endpoint and downloads `master_experience.yaml` from `yaml_content` as a browser file.
  - Show loading, error, and success feedback; keep import behavior unchanged.
- **Apple Native SwiftUI Parity (`apple/Packages/OutwallKit/`):**
  - Add an export action to `DossierView` / `DossierViewModel` that fetches the exported YAML and lets the user copy or share/save it locally.
- **Offline Verification & CI Coverage:**
  - Backend pytest: export happy path (valid YAML, exact canonical keys, no derived fields), `404` before configuration, user isolation, exported YAML contains no contact PII/header data, full export → import round-trip equivalence, parenthesis-aware comma preservation, categorized `skills` precedence over flat `verified_skills`, `title_variants` round-trip, and legacy comma-separated flat skill behavior.
  - Web Vitest (`DossierPage.test.tsx`) and Playwright (`web/e2e/smoke.spec.ts`): export click calls endpoint, downloads correct filename/content, error state renders.
  - Apple Swift Testing (`ScoutHQParityTests.swift`): export response decoding and action state.
  - All new tests wired into `.github/workflows/ci.yml` and `Makefile` (`make check`, `make web-check`, `make apple-check`).

**Out of Scope:**
- Including personal contact PII or the local candidate header in exported YAML or Dossier responses.
- Writing or watching `master_experience.yaml` on the server filesystem, automatic file sync, or three-way merge/conflict resolution between YAML and Dossier.
- Database schema changes or Alembic migrations (no Dossier schema changes required).
- Changes to scoring, tailoring, ATS ingestion, territories, or filtering.
- Exporting tailored resumes/PDFs or `.env` secrets.

## Capabilities

### New Capabilities
<!-- None: extends existing dossier, Web, and Apple parity capabilities. -->

### Modified Capabilities
- `dossier-management`: Add user-scoped `GET /api/v1/dossier/export-yaml`, deterministic import-compatible YAML serialization, lossless export/import round-trip guarantees, and comma-preserving skill normalization.
- `scout-hq-web-app`: Add the Dossier export button, download flow, feedback states, and offline component/e2e tests.
- `apple-scout-hq-parity`: Add matching native Dossier export action and offline Swift tests.

## Impact

- **Backend:** `backend/src/outwall/schemas.py` (`DossierYamlExportResponse`), `backend/src/outwall/services/dossier.py` (YAML serializer + round-trip normalization fixes), `backend/src/outwall/api/routes_dossier.py` (`GET /export-yaml`).
- **OpenAPI & Generated Clients:** `docs/openapi.json`, `web/src/api/generated.ts`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPITypes.swift`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPIOperations.swift`.
- **Clients:** `web/src/api/client.ts`, `web/src/api/queries.ts`, `web/src/features/dossier/DossierPage.tsx`, `apple/Packages/OutwallKit/Sources/OutwallCore/DossierViewModel.swift`, `apple/Packages/OutwallKit/Sources/OutwallUI/Views/DossierView.swift`.
- **Offline Test Suites:** `backend/tests/test_dossier.py`, `web/src/features/dossier/DossierPage.test.tsx`, `web/e2e/smoke.spec.ts`, `apple/Packages/OutwallKit/Tests/OutwallKitTests/ScoutHQParityTests.swift`.
- **Database:** none (no migration; existing `dossiers` table already stores all exported fields).
