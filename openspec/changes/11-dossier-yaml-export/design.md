# Design

## Context

`backend/src/outwall/services/dossier.py` already owns `parse_experience_yaml()` (`POST /api/v1/dossier/import-yaml`) and `upsert_dossier()`/`append_to_dossier()`. The `dossiers` table has no schema changes needed: `headline`, `summary`, `work_authorization_json`, `role_archetypes_json`, `skills_json`, `verified_skills_json`, `experience_highlights_json`, `verified_facts_json`, `education_json`, `publications_json`, `non_experience_guardrails_json`, `years_of_experience`, and YoE overage columns already hold every exported field.

Current import behavior that blocks a lossless round-trip:
- `_flatten_strings()` splits every string on `,` unconditionally, fragmenting labels like `DPDK (mbuf, memif, eventdev/DSW, trace)`.
- `parse_experience_yaml()` chooses `verified_skills` before `skills`, so categorized `skills` lose categories when both keys exist.
- `_parse_experience_highlights_with_facts()` only reads `titles` and `title_*` keys, ignoring `title_variants`.
- `_parse_work_authorization()` always ORs explicit flags with derived citizenship/clearance values, so an explicit `false` flag cannot round-trip when a related flag is `true`.

Clients are generated from `docs/openapi.json` (`web/src/api/generated.ts`, Apple `OutwallAPI/Generated/*.swift`) and checked for drift in CI.

## Goals / Non-Goals

**Goals:**
- Produce deterministic, import-compatible `master_experience.yaml` content in memory with a fixed canonical key order.
- Guarantee export → import equivalence for every structured Dossier field except regenerated fact ids/timestamps and `source_format`.
- Keep user scoping identical to existing Dossier endpoints and never expose contact PII or local header files.
- Keep the OpenAPI 3.1 contract and both generated clients in sync and all new verification offline.

**Non-Goals:**
- Database schema changes, Alembic migrations, or new tables.
- Server-side file writing, filesystem watching, or YAML-vs-Dossier merge/conflict resolution.
- Exporting tailored resumes/PDFs, contact headers, or `.env` secrets.
- Changing scoring, tailoring, ingestion, territories, or filtering behavior.

## Decisions

### 1. Data Model & User-Scoped Table Boundary

- **Shared Ingestion tables (unchanged):** `companies`, `jobs`, `expeditions`.
- **User-Scoped table (read-only in this slice):** `dossiers` keyed by `user_id` FK. The export endpoint resolves the Dossier via `get_dossier(db, user_id)` with the `get_current_user_id` dependency, matching `GET /api/v1/dossier`. No migration is added.
- **Export schema (`backend/src/outwall/schemas.py`):** `DossierYamlExportResponse { filename: str; yaml_content: str }`.
- **Route (`backend/src/outwall/api/routes_dossier.py`):** `GET /api/v1/dossier/export-yaml` returns `200 OK` with `filename="master_experience.yaml"` and `export_dossier_yaml(dossier)`, or `404 Not Found` (`"Dossier not configured for current user."`) when no row exists. The route never touches `data/resumes/<user_id>_header.json` or `tailor_output_dir`; the header stays exactly as written by the import/tailoring local flow.

### 2. Deterministic Canonical YAML Serialization

Add `export_dossier_yaml(dossier: Dossier) -> str` in `backend/src/outwall/services/dossier.py`:

- Convert the ORM row through `dossier_to_response()` (or model validation) so Pydantic defaults and field bounds apply, then build an ordered Python dict with exactly these top-level keys in this order:
  `headline`, `summary`, `work_authorization`, `role_archetypes`, `skills`, `experience_highlights`, `verified_facts`, `education`, `publications`, `non_experience_guardrails`, `years_of_experience`, `yoe_green_max_overage`, `yoe_amber_max_overage`.
- Nested keys in fixed order:
  - `work_authorization`: `us_citizen`, `canadian_citizen`, `us_work_authorized`, `canada_work_authorized`, `requires_sponsorship`, `has_security_clearance`, `security_clearances`, `itar_eligible`, `notes`.
  - `role_archetypes[]`: `name`, `description`, `target_titles`, `key_strengths`, `priority`.
  - `skills[]`: `{ category, items }` list entries (accepted by `_parse_categorized_skills` list-of-dicts branch, avoids mapping-key ambiguity and preserves exact category order/names and item strings without splitting).
  - `experience_highlights[]`: `organization`, `role`, `location`, `period`, `title_variants`, `highlights`, `technologies`.
  - `verified_facts[]`: `category`, `statement`, `tags`, `source` (omit `id` and `created_at`).
  - `education[]`: `degree`, `institution`, `location`, `period`, `note`.
  - `publications`: list of strings.
  - `non_experience_guardrails[]`: `skill`, `keywords`, `reason`, `require_mandatory_context`, `do_not_claim`, `do_not_ask_again` (omit `added_at`).
- Always include the top-level keys and the listed nested keys (using `null`/empty collections when absent) so key order and presence are deterministic. Omit all derived/server-owned keys: `id`, `user_id`, `verified_skills`, `effective_years_of_experience`, `source_format`, `created_at`, `updated_at`, guardrail `added_at`.
- Serialize with `yaml.safe_dump(payload, sort_keys=False, allow_unicode=True, default_flow_style=False)`. No filesystem writes anywhere in the service.

### 3. Comma-Preserving Skill Normalization

Replace unconditional splitting in `_flatten_strings()` with a depth-aware splitter for string values:
- Walk characters tracking nesting depth for `(`/`)` and `[`/`]`; split on `,` only when depth is zero.
- Keep characters inside brackets/parentheses (and the surrounding label) in one item, so `"DPDK (mbuf, memif, eventdev/DSW, trace)"` remains one skill and `"Tools [a, b]"` remains one item.
- Legacy flat strings without brackets such as `"C++, Python, Go"` split identically to today, with existing strip + case-insensitive dedupe.
- Unbalanced brackets degrade safely by not splitting beyond an unclosed opener rather than raising.

### 4. Import Precedence and Round-Trip Fixes

In `parse_experience_yaml()` / helpers:
- **Categorized skills precedence:** If `skills` is present and yields categorized entries via `_parse_categorized_skills`, use it as the category source and still compute `explicit_flat = _flatten_strings(sanitized.get("verified_skills"))` so `_sync_verified_skills()` derives the union. If categorized `skills` is absent/empty, fall back to `verified_skills` (which may be flat or categorized) or legacy aliases (`technical_skills`, `core_skills`).
- **`title_variants` alias:** In `_parse_experience_highlights_with_facts()`, read an optional `title_variants` mapping into the variants dict before `titles` and `title_*` keys (later sources overwrite/merge on the same key, deterministic). Export writes `title_variants` directly, so role variants survive round-trip; existing `titles`/`title_*` YAML continues to work.
- **Explicit work-authorization flags:** In `_parse_work_authorization()`, when a boolean key (`us_work_authorized`, `canada_work_authorized`, `has_security_clearance`, `itar_eligible`, etc.) is explicitly present in a mapping, honor its boolean value instead of OR-ing it with derived citizenship/clearance values; derive only when the key is absent. String work-authorization parsing and legacy YAML without explicit flags keep current derivation behavior. This makes `PUT`-stored combinations (e.g., `us_citizen: true`, `itar_eligible: false`) round-trip exactly.
- **Round-trip equivalence:** Exported YAML imports through `parse_experience_yaml()` to an equivalent `DossierUpsertRequest`; `verified_facts` ids and timestamps are regenerated (explicitly ignored), `source_format` becomes `"yaml"`, and experience `highlights` are exported as plain strings so no duplicate `experience_fact` entries are synthesized on import.
- **Derived `verified_skills`:** `skills` categories are the canonical skill source in exported YAML; `verified_skills` is omitted and re-derived on import via `_sync_verified_skills()`.

### 5. OpenAPI Contract and Client Generation

Regenerate from the app schema with existing commands (`make openapi`, `make web-types`, `make apple-types`) so `docs/openapi.json`, `web/src/api/generated.ts`, and Apple generated Swift types/operations include `DossierYamlExportResponse` and the `GET /api/v1/dossier/export-yaml` operation with zero drift. `web/src/api/types.ts` exports `DossierYamlExportResponse` from generated schemas. `OutwallAPIClientProtocol`/`OutwallAPIClient` add `getDossierYAMLExport()` (GET `/api/v1/dossier/export-yaml`).

### 6. Web/PWA Export Flow

- `apiClient.exportDossierYaml()` calls `GET /api/v1/dossier/export-yaml`; `useExportDossierYaml()` wraps it as a React Query mutation.
- `DossierPage` renders `Export Master YAML` in the `Import Runtime YAML` card (visible when a Dossier is loaded), wires loading label (`Exporting...`), disables duplicate clicks, and on success triggers a browser download: create a `Blob` from `yaml_content` (`application/x-yaml`), `URL.createObjectURL`, click a temporary `<a download={filename}>`, then revoke the URL. Success sets a status message; errors surface `ApiError.detail` in the existing alert. Import code path is unchanged.
- Client-side tests stub `URL.createObjectURL`/`revokeObjectURL` and anchor click in Vitest, and use Playwright `waitForEvent("download")` with the offline route mock.

### 7. Apple SwiftUI Export Flow

- `DossierViewModel` adds export state (`isExporting`, `exportedYAML`, `exportedFilename`, optional `exportedFileURL`) and `exportYAML() async -> Bool`: calls `client.getDossierYAMLExport()`, stores content, writes `master_experience.yaml` into a temporary file for sharing via `ShareLink`, sets a confirmation, and on error clears loading while setting `errorMessage`.
- `DossierView` adds an `Export YAML` toolbar action (and/or sheet) showing progress, the exported YAML with a Copy action using platform pasteboard (`UIPasteboard` on iOS, `NSPasteboard` on macOS behind `#if os`), and a `ShareLink` to save/share the file locally.
- Tests use the existing `OutwallAPIClient` + `MockHTTPTransport` pattern to verify request method/path, decoding, success state, and failure state offline.

## Failure Modes & Idempotency

- **No Dossier configured:** `GET /api/v1/dossier/export-yaml` returns `404` and writes nothing; repeated calls remain side-effect free.
- **Export idempotency:** `export_dossier_yaml()` is a pure read/serialization; repeated calls on unchanged data return byte-identical YAML (deterministic key order, no timestamps/ids emitted).
- **Malformed stored JSON:** `dossier_to_response()` Pydantic validation behavior is unchanged; export reuses the same validated models.
- **Import failure:** Malformed exported/imported YAML still returns `422` without modifying the persisted Dossier; PII stripping runs before parsing as today.
- **Bracket edge cases:** Unbalanced parentheses/brackets in a skill string never raise; splitting stops at the unclosed opener.
- **Client download/share failures:** Blob/download errors are caught in the Web handler and shown in the alert; Apple errors surface through `errorMessage` and reset `isExporting`.

## Risks / Trade-offs

- **Canonical skills list shape:** Export uses a list of `{category, items}` objects instead of a category mapping. Importer already supports this form; external consumers expecting a mapping can still parse the objects. Order and duplicate-safety are strictly better.
- **Work-authorization derivation semantics:** Honoring explicit boolean flags on import changes behavior only when a YAML mapping explicitly sets a flag that contradicts its citizenship/clearance derivation; legacy YAML omitting explicit flags keeps prior derivation.
- **Flat-only legacy skills:** Export intentionally omits `verified_skills`; a Dossier whose `skills` categories are empty but `verified_skills` is non-empty relies on the existing invariant that categorized `skills` are canonical. Tests cover categorized skills added via import/PUT/PATCH.
- **Offline download testing in jsdom:** Vitest must stub object URLs and anchor clicks; Playwright verifies the real browser download stream offline.
