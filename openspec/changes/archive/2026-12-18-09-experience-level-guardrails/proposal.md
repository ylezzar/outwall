# Proposal

## Why

Jobs requiring 10+ years of experience (for example, a Greenhouse posting requiring 10+ years of experience) currently receive Green Flares for candidates with roughly 6 years of experience (`5.75` years across `Mar 2020 – Dec 2025`). Today the Candidate Dossier has no structured years-of-experience (YoE) or tolerance fields, `SYSTEM_PROMPT` lacks an experience-gap rubric, and `apply_hard_rules()` only enforces Red Flare overrides for citizenship/clearance/ITAR, mandatory non-experience skills, and below-floor compensation—leaving seniority/YoE gating entirely to optimistic LLM judgment.

## What Changes

Introduce **09-experience-level-guardrails** — full-stack, user-configurable experience-level guardrails combining Dossier YoE/overage persistence, LLM prompt calibration, deterministic two-tier Flare enforcement (`amber` cap vs. `red` override) for newly scored jobs, OpenAPI multi-client sync, and Web/Apple Dossier UI parity:

**In Scope:**
- **Dossier Experience & Overage Configuration (Backend + Alembic `0006_dossier_experience_guardrails`):**
  - Add user-scoped columns on `dossiers`: `years_of_experience` (`Float | None`, nullable, `0 <= x <= 60`), `yoe_green_max_overage` (`Integer`, default `2`, `0 <= x <= 20`), and `yoe_amber_max_overage` (`Integer`, default `4`, `0 <= x <= 30`, validated `yoe_amber_max_overage >= yoe_green_max_overage`).
  - Expose computed read-only `effective_years_of_experience: int | None` on `DossierResponse` using standard half-up rounding (`5.75 -> 6`, `5.5 -> 6`, `5.4 -> 5`) from explicit `years_of_experience` when set, otherwise from merged non-overlapping `experience_highlights[].period` month spans.
  - Support optional runtime YAML import keys (`years_of_experience` / `yoe`, `yoe_green_max_overage`, `yoe_amber_max_overage`), defaulting cleanly to `2` / `4` and preserving existing customized overages on re-import when omitted.
- **Two-Tier Deterministic YoE Guardrails & LLM Prompt Calibration (Newly Scored Jobs):**
  - Pass `effective_years_of_experience`, `yoe_green_max_years`, and `yoe_amber_max_years` into `build_scoring_user_prompt()` when known, and add an explicit YoE rubric to `SYSTEM_PROMPT`.
  - Add deterministic `extract_required_years_of_experience()` and two-tier enforcement in `backend/src/outwall/scoring/hard_rules.py` applied across expedition scoring, the background scoring queue worker, and manual batch ingest:
    - `required <= effective_yoe + yoe_green_max_overage` (e.g., `0–8` yrs for `6` YoE): Green Flare allowed (no downgrade).
    - `effective_yoe + yoe_green_max_overage < required <= effective_yoe + yoe_amber_max_overage` (e.g., `9–10` yrs for `6` YoE, including `"10+ years"`): **Amber cap** — downgrade an LLM `green` verdict to `flare = "amber"`, `landing_odds = "Stretch"`, `score = min(score, 74)`, append the gap explanation to `main_gap`, set `hard_rule_triggered = True`, and record the reason in `hard_rule_reasons` (do not downgrade already-`amber` or `red` verdicts).
    - `required > effective_yoe + yoe_amber_max_overage` (e.g., `11+` yrs for `6` YoE): **Red override** — force `flare = "red"`, `landing_odds = "Skip"`, `score = min(score, 35)`, and append the dealbreaker to `dealbreakers` and `hard_rule_reasons`. Red rules always take precedence over Amber caps.
  - Scope deterministic JD extraction to mandatory/neutral lines (ignoring Preferred/Nice-to-Have sections and cues), use range lower bounds (`"7–10 years"` -> `7`), resolve degree-equivalency tracks against `dossier.education` (`"BS + 10 or MS + 8 or PhD + 5"` -> lowest qualifying track), take the `max` across distinct mandatory lines, and exclude company/product history false positives (`"for over 15 years, Company has..."`).
- **OpenAPI 3.1 Contract & Multi-Client Sync:** Export updated `docs/openapi.json` and regenerate `web/src/api/generated.ts` and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/` so all CI drift checks stay green.
- **Web/PWA Dossier UI (`web/src/features/dossier/DossierPage.tsx`):** Add an `Experience & Seniority Guardrails` section with optional decimal YoE override (showing auto-computed effective YoE when blank), Green/Amber max overage inputs with inline validation (`amber >= green`, non-negative), and live tabular Emerald/Amber/Crimson policy preview pills (`Green: 0–8 yrs`, `Amber: 9–10 yrs`, `Red: 11+ yrs`).
- **Apple Native SwiftUI Parity (`apple/Packages/OutwallKit/`):** Update `DossierViewModel.swift` and `DossierView.swift` to display `effective_years_of_experience` and computed band previews, validate and edit the YoE override and Green/Amber max overages, and persist changes via `PUT /api/v1/dossier`.
- **Offline Verification & CI Coverage:** Add offline automated tests in `pytest` (`test_dossier.py`, `test_hard_rules.py`, `test_scoring_engine.py`, `test_scoring_api.py`, `test_schema_and_seed.py`), Vitest (`DossierPage.test.tsx`), Playwright (`web/e2e/smoke.spec.ts`), and Swift Testing (`ScoutHQParityTests.swift`), all executed via `make check`, `make web-check`, `make apple-check`, and `.github/workflows/ci.yml`.

**Out of Scope:**
- Retroactively re-scoring or re-evaluating already-scored jobs in the database (applies to newly scored jobs only).
- Adding Stage-2 title-keyword exclusions for seniority titles (e.g., `Staff`, `Principal`) in `backend/seed/defaults.json`.
- Modifying Resume Tailoring Studio or ATS connectors.
- Changes to shared ingestion catalog tables (`companies`, `jobs`, `expeditions`).

## Capabilities

### New Capabilities
<!-- None: extends existing dossier, scoring, web, and Apple parity capabilities. -->

### Modified Capabilities
- `dossier-management`: Persist per-user `years_of_experience`, `yoe_green_max_overage`, and `yoe_amber_max_overage`, validate overage bounds, parse optional YAML keys, and compute half-up rounded `effective_years_of_experience`.
- `flare-scoring-engine`: Include YoE policy context in scoring prompts and enforce deterministic two-tier YoE guardrails (Amber cap vs. Red override) with mandatory-section scoping, range lower-bound parsing, degree-equivalency resolution, and Red-over-Amber precedence.
- `scout-hq-web-app`: Add the `Experience & Seniority Guardrails` editor and live band preview pills to the Web/PWA Dossier view with inline validation and offline Vitest/Playwright coverage.
- `apple-scout-hq-parity`: Add matching native macOS/iOS Dossier YoE override, overage editors, band preview, validation, and offline Swift Testing coverage.

## Impact

- **Database & Migrations:** `backend/src/outwall/models.py`, `backend/alembic/versions/0006_dossier_experience_guardrails.py` (user-scoped `dossiers` table only; idempotent migration with server defaults).
- **Backend Services & Scoring:** `backend/src/outwall/schemas.py`, `backend/src/outwall/services/dossier.py`, `backend/src/outwall/services/experience.py` (or dedicated experience helper), `backend/src/outwall/scoring/base.py`, `backend/src/outwall/scoring/prompts.py`, `backend/src/outwall/scoring/hard_rules.py`, `backend/src/outwall/services/scoring.py`, `backend/src/outwall/worker/runner.py`.
- **OpenAPI & Generated Clients:** `docs/openapi.json`, `web/src/api/generated.ts`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPITypes.swift`.
- **Clients:** `web/src/features/dossier/DossierPage.tsx`, `web/src/test/fixtures.ts`, `apple/Packages/OutwallKit/Sources/OutwallCore/DossierViewModel.swift`, `apple/Packages/OutwallKit/Sources/OutwallUI/Views/DossierView.swift`.
- **Offline Test Suites:** `backend/tests/test_dossier.py`, `backend/tests/test_hard_rules.py`, `backend/tests/test_scoring_engine.py`, `backend/tests/test_scoring_api.py`, `backend/tests/test_schema_and_seed.py`, `web/src/features/dossier/DossierPage.test.tsx`, `web/e2e/smoke.spec.ts`, `apple/Packages/OutwallKit/Tests/OutwallKitTests/ScoutHQParityTests.swift`.
