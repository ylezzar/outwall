# Proposal

## Why

Today there is no reliable way to target remote jobs in Canada inside Territories. Users can manually add a Territory with literal `Match Patterns` such as `remote - canada` or `canada (remote)`, but three structural gaps make that workaround brittle and incomplete:

1. **Flat OR-only literal phrase matching:** `backend/src/outwall/filtering/territory.py` checks whether any single phrase matches a location token. Adding `"canada"` matches on-site jobs anywhere in Canada (Montreal, Calgary, etc.), while listing literal phrases misses common formats such as `"Remote (US/Canada)"`, `"Remote - North America (US & Canada)"`, `"Remote, Ontario, Canada"`, `"Virtual Location - Canada"`, or `"Remote - CAN"`.
2. **Dropped structured remote metadata from ATS connectors:** Six connectors (`ashby.py`, `lever.py`, `smartrecruiters.py`, `workday.py`, `apple.py`, `amazon.py`) discard structured remote/hybrid/onsite fields (`isRemote`, `workplaceType`, `location.remote`, `location.hybrid`, `remoteType`, `homeOffice`, virtual flags). A posting listed as `"Canada"` with `isRemote: true` never contains `"remote"` in `locations`.
3. **Missing `remote_only` territory constraint and remote presets/defaults:** `Territory` has no `remote_only` boolean, `Job` has no `workplace_type` column, and neither `backend/seed/defaults.json` nor the Web/Apple UIs provide `remote_canada` / `remote_us` defaults or one-click presets.

## What Changes

Introduce **10-remote-territories** — a cohesive full-stack slice adding structured `workplace_type` normalization across ATS ingestion, `remote_only` territory matching with false-positive guardrails, `remote_canada` and `remote_us` default seeds and one-click UI presets, OpenAPI 3.1 multi-client sync, and Web/Apple UI parity:

**In Scope:**
- **Database Schema & Alembic Migration (`0007_remote_territories.py`):**
  - Shared catalog table `jobs`: add nullable `workplace_type` (`String(16)`, canonical values `"remote" | "hybrid" | "onsite" | None`).
  - User-scoped table `territories` (`user_id` FK): add `remote_only` (`Boolean`, non-null, default `False`, server default `false`/`0`).
- **ATS Connector `workplace_type` Normalization:**
  - Add `workplace_type: Literal["remote", "hybrid", "onsite"] | None = None` to `NormalizedJob` (`backend/src/outwall/connectors/base.py`).
  - Extract structured remote/hybrid/onsite metadata across connectors: Ashby (`workplaceType`, `isRemote`), Lever (`workplaceType`), SmartRecruiters (`location.remote`, `location.hybrid` in list & detail), Workday (`remoteType` in list & detail), Apple (`homeOffice` in list & detail), and Amazon (`location_type` / all-virtual location entries), leaving Greenhouse as `None` unless structured metadata is present.
  - Persist and reuse `workplace_type` in `backend/src/outwall/services/expedition.py` (including cached Workday detail reuse) and pass it into `evaluate_pre_detail()` and `evaluate_full_job()`.
- **Deterministic `remote_only` Territory Matching (`backend/src/outwall/filtering/territory.py`):**
  - Extend `match_territories(..., workplace_type: str | None = None)` cleanly (backwards-compatible default `None`).
  - Preserve exact existing behavior when `remote_only == False`.
  - When `remote_only == True`: require each matching location token to match the territory's geographic criteria (including exact-case ISO-3 `CAN` when `country == "CA"` without matching lowercase English `"can"` or California `"CA"`), NOT contain non-remote cues (`hybrid`, `on-site`, `onsite`, `in-office`, `in person`), AND either contain an explicit remote cue (`remote`, `virtual`, `work from home`, `wfh`, `home office`, `telecommute`, `telework`, `distributed`) OR inherit job-level remote context (`workplace_type == "remote"` or a standalone unqualified `"Remote"`/`"Virtual"`/`"WFH"` token while `workplace_type` is not `"hybrid"`/`"onsite"`).
  - Prevent cross-token false positives on mixed multi-location postings (for example, `["Remote - US", "Montreal, QC, Canada"]` MUST NOT match `remote_canada`).
  - Preserve priority tie-breaking (`"Toronto, ON, Canada (Remote)"` matches `toronto_on` primary + `["toronto_on", "remote_canada"]`).
- **Default Seed (`backend/seed/defaults.json` & `backend/src/outwall/seed.py`):**
  - Add `remote_canada` (`label: "Remote - Canada"`, `country: "CA"`, `currency: "CAD"`, `min_base_salary: 155000`, `priority: 7`, `remote_only: true`, Canadian country/province patterns, `state_abbrev: null`) and `remote_us` (`label: "Remote - US"`, `country: "US"`, `currency: "USD"`, `min_base_salary: 165000`, `priority: 8`, `remote_only: true`, United States country patterns, `state_abbrev: null`) for fresh installs; existing DBs are never overwritten automatically.
- **REST API & OpenAPI 3.1 Multi-Client Sync:**
  - Add `remote_only: bool = False` to `TerritoryUpsert` and `TerritoryResponse` (`GET`/`PUT /api/v1/territories`).
  - Add `workplace_type: Literal["remote", "hybrid", "onsite"] | None = None` to `JobSummaryResponse` (inherited by `JobDetailResponse`) and `PendingBatchJobItem`.
  - Add optional `workplace_type` query filter to `GET /api/v1/jobs` (`remote` | `hybrid` | `onsite`, returning `422` on invalid values).
  - Synchronize `docs/openapi.json`, `web/src/api/generated.ts`, and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/` with zero drift.
- **Web/PWA UI (`web/`):**
  - `TerritoriesPage.tsx`: `Remote Only` toggle per territory, `Remote Only` badge, and one-click `Add Remote - Canada` / `Add Remote - US` preset buttons when the matching slug is not yet configured.
  - `JobListItem.tsx` & `FlareFeedPage.tsx`: compact `Remote` / `Hybrid` workplace pill when `workplace_type` is set, plus optional `Workplace` filter dropdown in Flare Feed.
- **Apple Native SwiftUI Parity (`apple/Packages/OutwallKit/`):**
  - `TerritoriesViewModel.swift` & `TerritoriesView.swift`: `remoteOnly` binding on `TerritoryDraft`, `Toggle("Remote Only", ...)` in editor sheet, `Remote Only` badge in list, and one-click `Add Remote - Canada` / `Add Remote - US` preset buttons when absent.
  - `FlareRowView.swift` & `JobDetailView.swift`: display `Remote` / `Hybrid` badge when `workplace_type` is set.
- **Offline Verification & CI Coverage:** All new unit, API, Web (Vitest + Playwright), and Apple (Swift Testing) tests run offline using mocked fixtures under `make check`, `make web-check`, `make apple-check`, and `.github/workflows/ci.yml`.

**Out of Scope:**
- Retroactively re-evaluating previously filtered `user_job_states` rows on territory save (previously `filtered_location` jobs are re-evaluated automatically on the next expedition run).
- Parsing free-text job description bodies (`description_text`) to infer remote eligibility when neither ATS structured fields nor location strings indicate remote.
- Adding an `"onsite_only"` or `"hybrid_only"` territory filter mode.
- Changing Stage-3 AI scoring prompts, hard rules, or Resume Tailoring Studio.

## Capabilities

### New Capabilities
<!-- None: extends existing ingestion, filtering, API, web, and Apple parity capabilities. -->

### Modified Capabilities
- `ats-ingestion`: Normalize structured `workplace_type` (`"remote" | "hybrid" | "onsite" | None`) across supported ATS connectors, persist on `jobs`, and preserve cached values during expedition detail reuse.
- `territory-salary-filtering`: Add `remote_only` territory matching with per-token remote/non-remote gating, exact-case ISO-3 `CAN` matching, job-level remote context inheritance, mixed multi-location false-positive prevention, and priority tie-breaking.
- `expedition-api`: Seed `remote_canada` and `remote_us` on fresh installs, persist/return `remote_only` on territory endpoints, expose `workplace_type` on job payloads, add `GET /api/v1/jobs?workplace_type=...`, and sync OpenAPI-generated Web and Apple clients.
- `scout-hq-web-app`: Add `Remote Only` toggle, badge, and one-click `Add Remote - Canada` / `Add Remote - US` presets to Territories, plus `Remote` / `Hybrid` workplace pills and a `Workplace` filter dropdown in Flare Feed.
- `apple-scout-hq-parity`: Add native macOS/iOS `Remote Only` toggle, badge, and one-click `Add Remote - Canada` / `Add Remote - US` presets in Territories, plus `Remote` / `Hybrid` badges in Flare rows and job detail.

## Impact

- **Database & Migrations:** `backend/src/outwall/models.py`, `backend/alembic/versions/0007_remote_territories.py` (`jobs.workplace_type`, `territories.remote_only`), `backend/seed/defaults.json`, `backend/src/outwall/seed.py`.
- **Connectors & Ingestion:** `backend/src/outwall/connectors/base.py`, `ashby.py`, `lever.py`, `smartrecruiters.py`, `workday.py`, `apple.py`, `amazon.py`, `greenhouse.py`, `backend/src/outwall/services/expedition.py`.
- **Filtering & API:** `backend/src/outwall/filtering/territory.py`, `backend/src/outwall/filtering/pipeline.py`, `backend/src/outwall/schemas.py`, `backend/src/outwall/api/routes_territories.py`, `backend/src/outwall/api/routes_jobs.py`.
- **OpenAPI & Generated Clients:** `docs/openapi.json`, `web/src/api/generated.ts`, `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/`.
- **Web/PWA Client:** `web/src/features/territories/TerritoriesPage.tsx`, `web/src/features/flare-feed/JobListItem.tsx`, `web/src/features/flare-feed/FlareFeedPage.tsx`, `web/src/test/fixtures.ts`.
- **Apple Client:** `apple/Packages/OutwallKit/Sources/OutwallCore/TerritoriesViewModel.swift`, `apple/Packages/OutwallKit/Sources/OutwallUI/Views/TerritoriesView.swift`, `apple/Packages/OutwallKit/Sources/OutwallUI/Views/FlareRowView.swift`, `apple/Packages/OutwallKit/Sources/OutwallUI/Views/JobDetailView.swift`.
- **Offline Test Suites:** `backend/tests/test_schema_and_seed.py`, `backend/tests/test_connectors.py`, `backend/tests/test_filtering.py`, `backend/tests/test_api_integration.py`, `web/src/features/territories/TerritoriesPage.test.tsx`, `web/src/features/flare-feed/FlareFeedPage.test.tsx`, `web/e2e/smoke.spec.ts`, `apple/Packages/OutwallKit/Tests/OutwallKitTests/ScoutHQParityTests.swift`, `apple/Packages/OutwallKit/Tests/OutwallKitTests/OpenAPIClientContractTests.swift`.
