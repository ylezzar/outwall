# Tasks

## 1. Backend Export Schema, Serializer & Lossless Import Fixes

- [x] 1.1 Add `DossierYamlExportResponse { filename: str; yaml_content: str }` to `backend/src/outwall/schemas.py` and verify it imports and builds OpenAPI schema fields in offline tests.
- [x] 1.2 Implement `_split_commas_outside_brackets()` and update `_flatten_strings()` in `backend/src/outwall/services/dossier.py` to split commas only at parenthesis/bracket depth zero; verify offline tests in `backend/tests/test_dossier.py` for `DPDK (mbuf, memif, eventdev/DSW, trace)`, `Tools [a, b]`, and legacy flat `"C++, Python, Go"` splitting with dedupe.
- [x] 1.3 Update `parse_experience_yaml()` / `_parse_categorized_skills()` so categorized `skills` takes precedence over flat `verified_skills` (syncing the union into `verified_skills`) while keeping the flat `verified_skills` → `general` category fallback when categories are absent; verify with offline tests in `backend/tests/test_dossier.py`.
- [x] 1.4 Update `_parse_experience_highlights_with_facts()` to accept `title_variants` as a mapping alias alongside `titles` and `title_*` keys, and update `_parse_work_authorization()` to honor explicit boolean flags instead of OR-ing them with derived citizenship/clearance values while keeping legacy YAML derivation; verify with offline tests in `backend/tests/test_dossier.py` covering `title_variants` round-trip and explicit flag combinations (e.g., `us_citizen: true`, `itar_eligible: false`).
- [x] 1.5 Implement `export_dossier_yaml(dossier: Dossier) -> str` in `backend/src/outwall/services/dossier.py` with fixed canonical top-level and nested key orders, exact categorized `skills` list items (no re-splitting), no derived/server-owned fields (`id`, `user_id`, `verified_skills`, `effective_years_of_experience`, `source_format`, `created_at`, `updated_at`, guardrail `added_at`), and `yaml.safe_dump(..., sort_keys=False, allow_unicode=True, default_flow_style=False)` in memory only; verify with offline tests in `backend/tests/test_dossier.py` asserting valid YAML, exact canonical keys/order, deterministic repeated output, and absence of derived fields.
- [x] 1.6 Verify full export → import round-trip equivalence in `backend/tests/test_dossier.py` (headline, summary, work authorization including explicit flags, archetypes, skill categories/items with parenthesized commas, experience highlights with `title_variants`, verified facts ignoring ids/timestamps, education, publications, guardrails without `added_at`, `years_of_experience`, `yoe_green_max_overage`, `yoe_amber_max_overage`), plus a test that exported YAML contains no contact PII and leaves a local `data/resumes/<user_id>_header.json` file untouched.

## 2. Export API Endpoint & Offline API Tests

- [x] 2.1 Add `GET /api/v1/dossier/export-yaml` in `backend/src/outwall/api/routes_dossier.py` returning `DossierYamlExportResponse(filename="master_experience.yaml", yaml_content=export_dossier_yaml(dossier))` for the active user and `404 Not Found` when no Dossier exists, with strict per-user isolation and no header/file reads or writes; verify with FastAPI `TestClient` offline tests in `backend/tests/test_scoring_api.py` (or `test_dossier.py`) covering `200` happy path, `404` before configuration, and user A/user B isolation.

## 3. OpenAPI 3.1 Contract & Multi-Client Type Sync

- [x] 3.1 Run `make openapi`, `make web-types`, and `make apple-types` to update `docs/openapi.json`, `web/src/api/generated.ts`, `web/src/api/types.ts`, and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPITypes.swift` + `OpenAPIOperations.swift`, and verify `make openapi-check`, `make web-types-check`, and `make apple-types-check` pass with zero drift.

## 4. Web/PWA Dossier Export UI & Offline Tests

- [x] 4.1 Add `exportDossierYaml()` to `web/src/api/client.ts` (`GET /api/v1/dossier/export-yaml`) and `useExportDossierYaml()` to `web/src/api/queries.ts`, export `DossierYamlExportResponse` in `web/src/api/types.ts`, and add an offline `apiClient` test in `web/src/api/client.test.ts`.
- [x] 4.2 Update `web/src/features/dossier/DossierPage.tsx` to render the `Export Master YAML` button next to the runtime YAML import card (when a Dossier is loaded) with loading (`Exporting...`/disabled), success, and error states, downloading `master_experience.yaml` from `yaml_content` via Blob + temporary anchor while leaving import behavior unchanged; verify offline Vitest tests in `web/src/features/dossier/DossierPage.test.tsx` for request path, download filename/content, loading state, and error alert, plus add a `mockDossierYamlExport` fixture to `web/src/test/fixtures.ts`.
- [x] 4.3 Add an offline Playwright assertion in `web/e2e/smoke.spec.ts` (with a mocked `GET /api/v1/dossier/export-yaml` route) that clicks `Export Master YAML`, captures the download event, verifies suggested filename `master_experience.yaml` and YAML content, and renders an export error state on a mocked failure route.

## 5. Apple Native SwiftUI Dossier Export Parity & Offline Tests

- [x] 5.1 Add `getDossierYAMLExport() async throws -> DossierYamlExportResponse` to `OutwallAPIClientProtocol` and `OutwallAPIClient` in `apple/Packages/OutwallKit/Sources/OutwallAPI/OutwallAPIClient.swift` (GET `/api/v1/dossier/export-yaml`) with offline decoding coverage.
- [x] 5.2 Extend `apple/Packages/OutwallKit/Sources/OutwallCore/DossierViewModel.swift` with export state (`isExporting`, `exportedYAML`, `exportedFilename`, temporary file URL) and `exportYAML() async -> Bool` handling success, loading, and error states, and update `apple/Packages/OutwallKit/Sources/OutwallUI/Views/DossierView.swift` with an export action plus copy and `ShareLink` share/save controls for `master_experience.yaml`.
- [x] 5.3 Add offline Swift Testing coverage in `apple/Packages/OutwallKit/Tests/OutwallKitTests/ScoutHQParityTests.swift` verifying `GET /api/v1/dossier/export-yaml` request method/path, `DossierYamlExportResponse` decoding, successful export state (YAML content, filename, share URL), and error handling with `MockHTTPTransport` and zero live network calls; verify `make apple-check` passes.

## 6. Full CI Parity Verification

- [x] 6.1 Confirm all updated and new backend, Web, and Apple tests execute automatically under `.github/workflows/ci.yml` and `Makefile`, and run `make check`, `make web-check`, and `make apple-check` locally with zero live network calls.

## Workflow follow-up

- Sync delta specs (`dossier-management`, `scout-hq-web-app`, `apple-scout-hq-parity`) and archive `11-dossier-yaml-export` under `openspec/changes/archive/` after implementation and verification complete.
- Work on `feat/11-dossier-yaml-export` from latest `origin/main`, commit locally in Conventional Commit style after each verified task group, fill out `.github/pull_request_template.md`, and merge via Pull Request (rebase and merge); never push without asking.
