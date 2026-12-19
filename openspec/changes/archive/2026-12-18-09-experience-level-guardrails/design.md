# Design

## Context

See `proposal.md` (`Why`) for the motivating defect (a Greenhouse posting requiring 10+ years of experience receiving a Green Flare for a candidate with `5.75` years of experience).

Currently:
- `dossiers` (user-scoped table, `user_id` FK) stores `experience_highlights_json` (free-text `period` strings), `education_json`, `work_authorization_json`, and `non_experience_guardrails_json`, with no structured YoE or seniority-tolerance fields.
- `apply_hard_rules()` in `backend/src/outwall/scoring/hard_rules.py` already segments job descriptions into `mandatory`, `preferred`, and `neutral` lines via `_segment_description()`, and enforces Red-only overrides (`flare = "red"`, `landing_odds = "Skip"`, `score <= 35`).
- All three Stage-3 scoring entry points—`score_expedition()`, `ScoringWorker` (`worker/runner.py`), and `ingest_batch_scores()`—route through `_persist_evaluated_state()` in `backend/src/outwall/services/scoring.py`.
- OpenAPI 3.1 (`docs/openapi.json`) drives generated clients in `web/src/api/generated.ts` and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/OpenAPITypes.swift`.

## Goals / Non-Goals

**Goals:**
- Keep YoE thresholds strictly user-scoped on `dossiers` so multi-user isolation holds with zero global config leakage.
- Compute `effective_years_of_experience` deterministically with half-up rounding (`5.75 -> 6`) so neither the prompt nor clients drift.
- Reuse `_segment_description()` and `_persist_evaluated_state()` so every scoring path enforces identical two-tier rules (`green` -> `amber` cap vs. `red` override).
- Keep all Alembic, API, Web, and Apple contract updates idempotent and fully covered by offline CI checks.

**Non-Goals:**
- Retroactive re-evaluation or re-scoring of previously scored `user_job_states` rows.
- Modifying shared ingestion tables (`companies`, `jobs`, `expeditions`) or Stage-2 keyword filtering.
- Introducing external NLP dependencies or extra LLM calls to parse JD experience requirements.

## Decisions

### 1. Data Model Separation & Migration (`0006_dossier_experience_guardrails.py`)

- **Shared Ingestion Tables (unchanged):** `companies`, `jobs`, `expeditions`.
- **User-Scoped Table (modified):** `dossiers` (`user_id` FK -> `users.id`):
  - `years_of_experience`: `Float`, nullable (`None` = auto-compute from `experience_highlights[].period`).
  - `yoe_green_max_overage`: `Integer`, `nullable=False`, `server_default="2"`.
  - `yoe_amber_max_overage`: `Integer`, `nullable=False`, `server_default="4"`.
- **Alternative considered:** Storing YoE tolerances in `.env` / `Settings`. Rejected because tolerances are per-user candidate preferences, and the user requested full-stack configuration synced across API, Web, and Apple clients.
- **Idempotency:** Migration `0006_dossier_experience_guardrails` follows `0004_dossier_education_publications.py`—inspecting existing columns with `sa.inspect(bind)` and using `op.batch_alter_table("dossiers")` with explicit `server_default`s so upgrading existing SQLite or Postgres databases is safe, idempotent, and reversible.

### 2. Experience Period Parsing & Half-Up Rounding

Create a focused, pure-Python helper module (`backend/src/outwall/services/experience.py` or `backend/src/outwall/scoring/experience.py`) shared by `dossier.py` and `scoring/`:

- **Explicit override precedence:** If `dossier.years_of_experience is not None`, compute `int(Decimal(str(val)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))` (`5.75 -> 6`, `5.5 -> 6`, `5.4 -> 5`). Using `Decimal` avoids binary floating-point banker's rounding surprises (`round(2.5) == 2`).
- **Auto-compute from `experience_highlights[].period`:**
  - Parse period strings supporting short/full month names (`Jan`–`Dec`, `January`–`December`), bare years (`2021 – 2024`), dash variants (`-`, `–`, `—`, `to`), and end markers (`Present`, `Current`, `Now` -> current UTC `(year, month)`).
  - Convert each parsed range into a half-open month index interval `[start_ym, end_ym)` where `ym = year * 12 + (month - 1)`.
  - Sort and merge overlapping/adjacent intervals before summing total months so concurrent roles are never double-counted.
  - Round merged months half-up to integer years: `(total_months + 6) // 12`.
  - Check reference case: `Mar 2020 – Oct 2021` (`19` months) + `Oct 2021 – Dec 2025` (`50` months) = `69` months = `5.75` years -> `(69 + 6) // 12 = 6`.
- **Fallback:** Return `None` when override is `None` and zero valid intervals parse.

### 3. Deterministic JD Experience Extraction

Add `extract_required_years_of_experience(description_text, education=None) -> int | None` reused by `hard_rules.py`:

- **Section scoping:** Reuse `_segment_description()` from `hard_rules.py`. Inspect only `mandatory_lines` (skipping lines matching `_PREFERRED_CUE_RE`) and `neutral_lines` (skipping `_PREFERRED_CUE_RE`, requiring `_MANDATORY_CUE_RE` or `not saw_heading`). Never inspect `preferred_lines`.
- **False-positive filtering:** Exclude company/product history lines (e.g., `for (?:over|more than)? N+ years,?\s+(?:we|our|the company)`, `in business`, `years ago`, `past N years`, `founded`).
- **Requirement patterns (`1 <= N <= 30`):**
  - Ranges (`"7–10 years"`, `"7 to 10 years"`) -> take the lower bound `N` (`7`).
  - Open-ended/minimum (`"10+ years"`, `"minimum of 10 years"`, `"at least 10 years"`, `"10 or more years"`) -> `N` (`10`).
  - Require experience/qualification context (e.g., `experience`, `years of`, `industry`, `software`, `engineering`, `building`, `hands-on`, or bulleted degree+years expressions).
- **Degree-equivalency resolution:**
  - Rank candidate's highest degree from `dossier.education` (`phd`/`doctorate` = 3, `m.a.sc`/`m.sc`/`m.s`/`master`/`m.eng`/`mba` = 2, `b.a.sc`/`b.sc`/`b.s`/`bachelor`/`b.eng` = 1, none = 0).
  - When a line expresses multiple degree+year tracks (e.g., `"BS + 10 years, MS + 8 years, or PhD + 5 years"`), select the lowest year requirement among tracks `<= candidate_highest_degree` (if candidate has no matching/recorded degree, fall back to the lowest explicitly listed track so unknown education never causes false rejections).
- **Aggregation:** Across all qualifying mandatory lines, return `max(candidates)` or `None` if no valid requirement is detected.

### 4. Two-Tier Hard-Rule Enforcement & Precedence

Extend `apply_hard_rules()` (keeping existing parameters backwards-compatible with defaults):
- New optional inputs: `effective_yoe: int | None = None`, `yoe_green_max_overage: int = 2`, `yoe_amber_max_overage: int = 4`, `education: list[EducationEntry] | None = None`.
- Add `severity: Literal["none", "amber", "red"]` (or derive cleanly) on `HardRuleResult` while preserving `output`, `triggered`, and `reasons`.
- **Red tier evaluated first:** Citizenship, clearance, ITAR, `non_experience_guardrails`, `below_floor` salary, and YoE `required > effective_yoe + yoe_amber_max_overage`. If any Red rule triggers -> `flare = "red"`, `landing_odds = "Skip"`, `score = min(score, 35)`, append all Red reasons to `dealbreakers` and `reasons`, `triggered = True`.
- **Amber tier evaluated only if no Red rule triggered:** If `effective_yoe is not None` and `max_green < required <= max_amber`:
  - Record reason in `reasons` (`"Experience cap: role requires {required}+ yrs vs {effective_yoe} effective yrs (Amber band {max_green + 1}–{max_amber} yrs)"`).
  - If `output.flare == "green"`: downgrade to `flare = "amber"`, `landing_odds = "Stretch"`, `score = min(score, 74)`, append concise note to `main_gap`, set `triggered = True`.
  - If `output.flare` is already `"amber"` or `"red"`: preserve the existing verdict untouched (`triggered = False`).
- **Prompt calibration:** When `effective_yoe is not None`, include `effective_years_of_experience`, `yoe_green_max_years`, and `yoe_amber_max_years` in `build_scoring_user_prompt()` and extend `SYSTEM_PROMPT` with the matching Green/Amber/Red rubric.

### 5. YAML Import, `PATCH`, and Multi-Client Sync

- **`PUT /api/v1/dossier`:** Full replacement for YoE override and overage fields, enforcing `yoe_amber_max_overage >= yoe_green_max_overage` via Pydantic `@model_validator`.
- **`PATCH /api/v1/dossier`:** Unchanged payload; leaves `years_of_experience`, `yoe_green_max_overage`, and `yoe_amber_max_overage` untouched.
- **`POST /api/v1/dossier/import-yaml`:** Parse optional `years_of_experience` (alias `yoe`), `yoe_green_max_overage`, and `yoe_amber_max_overage`. When overage keys are omitted during a re-import for a user with an existing dossier, carry forward the user's persisted overages instead of silently resetting them to `2`/`4`.
- **Web (`DossierPage.tsx`) & Apple (`DossierViewModel.swift` / `DossierView.swift`):** Both clients read the OpenAPI-generated types (`docs/openapi.json` -> `web/src/api/generated.ts` and `OpenAPITypes.swift`), compute the live band preview locally using the same half-up rounding rule (`Math.floor(x + 0.5)` / `rounded(.toNearestOrAwayFromZero)`), validate `amber >= green` and numeric bounds inline before calling `PUT`, and display Emerald/Amber/Crimson policy pills.

## Risks / Trade-offs

- **Regex extraction false positives on unusual JD phrasing** → Scoped strictly to mandatory/neutral lines via `_segment_description()`, company-history exclusions, `1..30` year bounds, range lower-bound selection, and degree-equivalency resolution; uncertain lines return `None` rather than falsely downgrading a strong fit.
- **Ambiguous `"or equivalent experience"` lines without numbers** → Handled naturally because lines without numeric minimums are ignored; degree+years tracks resolve to the lowest qualifying degree track.
- **Rounding drift between backend and clients** → Backend returns canonical read-only `effective_years_of_experience`, and clients use matching half-up rounding strictly for live unsaved input previews before refreshing from the `PUT` response.
- **Existing SQLite/Postgres databases lacking new columns** → `0006_dossier_experience_guardrails` checks column presence via `sa.inspect(bind)` and applies `server_default` values (`2`, `4`) so all existing dossiers immediately operate safely.

## Migration Plan

1. Apply Alembic migration `0006_dossier_experience_guardrails` (`alembic -c backend/alembic.ini upgrade head`), adding nullable `years_of_experience` and defaulted `yoe_green_max_overage = 2`, `yoe_amber_max_overage = 4` to `dossiers`.
2. Deploy updated backend, OpenAPI schema, Web bundle, and Apple client DTOs.
3. Rollback: Run `alembic downgrade 0005_scheduled_expeditions` (drops the three columns via `batch_alter_table` after checking column existence).
