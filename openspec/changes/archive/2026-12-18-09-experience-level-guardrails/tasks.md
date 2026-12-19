# Tasks

## 1. Dossier Schema, Migration & Experience Calculation

- [x] 1.1 Add `years_of_experience` (`Float | None`), `yoe_green_max_overage` (`Integer`, default `2`), and `yoe_amber_max_overage` (`Integer`, default `4`) to `Dossier` in `backend/src/outwall/models.py`, create idempotent Alembic migration `backend/alembic/versions/0006_dossier_experience_guardrails.py` using `sa.inspect(bind)` and `op.batch_alter_table("dossiers")` with `server_default` values and reversible downgrade, and verify `make migrate-check` plus schema tests in `backend/tests/test_schema_and_seed.py` pass.
- [x] 1.2 Implement pure-Python experience helpers (e.g., `backend/src/outwall/services/experience.py`) for merging non-overlapping `experience_highlights[].period` month intervals (supporting `MMM YYYY`, full month names, bare years, dash variants, and `Present`/`Current`/`Now`), half-up rounding via `Decimal` (`5.75 -> 6`, `5.5 -> 6`, `5.4 -> 5`), and highest-degree classification from `education`, verified with unit tests covering `Mar 2020 – Oct 2021` + `Oct 2021 – Dec 2025` (`69` months -> `6`), overlaps, and unparseable/empty periods.
- [x] 1.3 Update `DossierUpsertRequest`, `DossierResponse` (adding read-only `effective_years_of_experience: int | None`), `backend/src/outwall/services/dossier.py` (`PUT`, `PATCH`, and optional YAML import keys `years_of_experience`/`yoe`, `yoe_green_max_overage`, `yoe_amber_max_overage`, preserving existing custom overages when omitted on re-import), and `@model_validator` bounds enforcement (`0 <= yoe <= 60`, `0 <= green <= 20`, `0 <= amber <= 30`, `amber >= green`); verify with offline unit and FastAPI `TestClient` tests in `backend/tests/test_dossier.py` (including `422` cases, half-up rounding, `PATCH` preservation, and YAML re-import preservation).

## 2. Two-Tier YoE Guardrails & Scoring Prompt Calibration

- [x] 2.1 Implement deterministic `extract_required_years_of_experience(description_text, education=None)` and extend `apply_hard_rules()` in `backend/src/outwall/scoring/hard_rules.py` to support optional `effective_yoe`, `yoe_green_max_overage`, `yoe_amber_max_overage`, and `education` with mandatory-vs-preferred section scoping, company-history exclusions, range lower bounds (`7–10 years` -> `7`), degree-equivalency resolution, `max` across mandatory lines, Red-over-Amber precedence, Amber cap (`flare = "amber"`, `landing_odds = "Stretch"`, `score <= 74`, `main_gap` note, only downgrading `green`), and Red override (`flare = "red"`, `landing_odds = "Skip"`, `score <= 35`, `dealbreakers` entry); verify all scenarios with offline unit tests in `backend/tests/test_hard_rules.py`.
- [x] 2.2 Add `effective_years_of_experience`, `yoe_green_max_overage`, `yoe_amber_max_overage` fields to `ScoringDossierInput` (`backend/src/outwall/scoring/base.py`), emit explicit YoE bounds and rubric in `SYSTEM_PROMPT` / `build_scoring_user_prompt()` (`backend/src/outwall/scoring/prompts.py`) when `effective_years_of_experience` is known, and pass the new arguments through `_dossier_to_scoring_input()` and `_persist_evaluated_state()` (`backend/src/outwall/services/scoring.py`) so expedition scoring, background queue worker (`worker/runner.py`), and manual batch ingest share identical enforcement; verify with offline mocked tests in `backend/tests/test_scoring_engine.py` and `backend/tests/test_scoring_api.py`.

## 3. OpenAPI 3.1 Contract & Multi-Client Type Sync

- [x] 3.1 Run `make openapi`, `make web-types`, and `make apple-types` to synchronize `docs/openapi.json`, `web/src/api/generated.ts`, and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPITypes.swift`, and verify `make openapi-check`, `make web-types-check`, and `make apple-types-check` pass with zero drift.

## 4. Web/PWA Dossier Experience Guardrails UI

- [x] 4.1 Update `web/src/features/dossier/DossierPage.tsx` to add the `Experience & Seniority Guardrails` section (optional decimal `years_of_experience` override input showing auto-computed effective YoE when blank, `yoe_green_max_overage` and `yoe_amber_max_overage` inputs with inline `amber >= green` and non-negative validation blocking `PUT`, and live Emerald/Amber/Crimson tabular band preview pills), update `web/src/test/fixtures.ts`, and verify offline component tests in `web/src/features/dossier/DossierPage.test.tsx`.
- [x] 4.2 Update `web/e2e/smoke.spec.ts` to assert rendering, inline validation, and save flow for the `Experience & Seniority Guardrails` section against mocked offline fixtures, and confirm `make web-check` passes.

## 5. Apple Native SwiftUI Dossier Parity

- [x] 5.1 Update `apple/Packages/OutwallKit/Sources/OutwallCore/DossierViewModel.swift` and `apple/Packages/OutwallKit/Sources/OutwallUI/Views/DossierView.swift` to load, preview (`Green`/`Amber`/`Red` year bands with half-up rounding), edit, and validate `years_of_experience`, `yoe_green_max_overage`, and `yoe_amber_max_overage` before calling `PUT /api/v1/dossier`, and add offline unit tests in `apple/Packages/OutwallKit/Tests/OutwallKitTests/ScoutHQParityTests.swift`; verify `make apple-check` passes.

## 6. Full CI Parity Verification

- [x] 6.1 Confirm all updated and new backend, web, and Apple tests run automatically under `.github/workflows/ci.yml` and `Makefile`, and run `make check`, `make web-check`, and `make apple-check` locally with zero live network calls.

## Workflow follow-up

- Sync delta specs (`dossier-management`, `flare-scoring-engine`, `scout-hq-web-app`, `apple-scout-hq-parity`) and archive `09-experience-level-guardrails` under `openspec/changes/archive/` after implementation and verification complete.
- Fill out `.github/pull_request_template.md` and merge `feat/09-experience-level-guardrails` via Pull Request (rebase and merge).
