# Tasks

## 1. Database Schema, Migration & Default Seed

- [x] 1.1 Add nullable `workplace_type: Mapped[str | None]` (`String(16)`) to `Job` and non-null `remote_only: Mapped[bool]` (`Boolean`, default `False`, `server_default=sa.false()`) to `Territory` in `backend/src/outwall/models.py`, create idempotent Alembic migration `backend/alembic/versions/0007_remote_territories.py` chaining from `0006_dossier_experience_guardrails` using `sa.inspect(bind)` and `op.batch_alter_table(...)` with reversible downgrade, and verify `make migrate-check` plus cycle tests in `backend/tests/test_schema_and_seed.py`.
- [x] 1.2 Add `remote_canada` (`country: "CA"`, `currency: "CAD"`, `min_base_salary: 155000`, `priority: 7`, `state_abbrev: null`, `remote_only: true`, Canadian country/province patterns) and `remote_us` (`country: "US"`, `currency: "USD"`, `min_base_salary: 165000`, `priority: 8`, `state_abbrev: null`, `remote_only: true`, United States country patterns) to `backend/seed/defaults.json`, update `seed_defaults()` in `backend/src/outwall/seed.py` to persist `remote_only`, and update `backend/tests/test_schema_and_seed.py` to assert fresh-DB seeding includes both remote presets without overwriting existing user territories.

## 2. ATS Connector Workplace-Type Normalization

- [x] 2.1 Add `WorkplaceType = Literal["remote", "hybrid", "onsite"]`, `normalize_workplace_type()`, and `NormalizedJob.workplace_type: WorkplaceType | None = None` in `backend/src/outwall/connectors/base.py`; implement structured extraction in `ashby.py` (`workplaceType`, `isRemote`), `lever.py` (`workplaceType`), `smartrecruiters.py` (`location.hybrid`, `location.remote` in list & detail), `workday.py` (`remoteType` in list & detail), `apple.py` (`homeOffice` in list & detail), and `amazon.py` (`location_type` / all-virtual entries only, never mixed), leaving `greenhouse.py` as `None` without structured metadata; persist and reuse `jobs.workplace_type` in `backend/src/outwall/services/expedition.py` and pass it to `evaluate_pre_detail()` / `evaluate_full_job()`. Add offline fixture unit tests in `backend/tests/test_connectors.py`.

## 3. Remote-Only Territory Filtering Engine

- [x] 3.1 Extend `match_territories(..., workplace_type: str | None = None)` in `backend/src/outwall/filtering/territory.py` and thread `workplace_type` through `evaluate_pre_detail()` and `evaluate_full_job()` in `backend/src/outwall/filtering/pipeline.py`: preserve existing behavior when `remote_only == False`, enforce per-token non-remote exclusions (`hybrid`, `on-site`, `onsite`, `in-office`, `in person`), explicit remote cues or valid job-level remote context (`workplace_type == "remote"` or standalone unqualified remote token while non-hybrid/onsite), exact-case ISO-3 `CAN` matching for `country == "CA"`, and priority tie-breaking. Add comprehensive positive/negative/edge-case tests in `backend/tests/test_filtering.py` (including `"Remote - CA"`, lowercase `"can"`, mixed `["Remote - US", "Montreal, QC, Canada"]`, hybrid rejections, `toronto_on` vs `remote_canada` tie-breaking, and `remote_us` matching/priority/rejection cases).

## 4. REST API & OpenAPI 3.1 Multi-Client Sync

- [x] 4.1 Add `remote_only: bool = False` to `TerritoryUpsert` and `TerritoryResponse` (`backend/src/outwall/schemas.py`, `backend/src/outwall/api/routes_territories.py`), add `workplace_type: WorkplaceType | None = None` to `JobSummaryResponse` and `PendingBatchJobItem`, and add optional `workplace_type` query filtering (`422` on invalid values) to `GET /api/v1/jobs` (`backend/src/outwall/api/routes_jobs.py`). Verify with offline FastAPI `TestClient` tests in `backend/tests/test_api_integration.py`.
- [x] 4.2 Run `make openapi`, `make web-types`, and `make apple-types` to synchronize `docs/openapi.json`, `web/src/api/generated.ts`, and `apple/Packages/OutwallKit/Sources/OutwallAPI/Generated/`, and verify `make openapi-check`, `make web-types-check`, and `make apple-types-check` pass with zero drift.

## 5. Web/PWA Territories & Flare Feed UI

- [x] 5.1 Update `web/src/features/territories/TerritoriesPage.tsx` with a per-territory `Remote Only` toggle, `Remote Only` badge, and one-click `Add Remote - Canada` / `Add Remote - US` preset buttons when the matching slug is absent from drafts; update `web/src/test/fixtures.ts` and add offline Vitest coverage in `web/src/features/territories/TerritoriesPage.test.tsx`.
- [x] 5.2 Update `web/src/features/flare-feed/JobListItem.tsx` and `web/src/features/flare-feed/FlareFeedPage.tsx` to render `Remote` / `Hybrid` workplace pills and add a `Workplace` filter dropdown wired to `GET /api/v1/jobs?workplace_type=...`; add offline coverage in `web/src/features/flare-feed/FlareFeedPage.test.tsx` and `web/e2e/smoke.spec.ts`.

## 6. Apple Native SwiftUI Parity

- [x] 6.1 Update `apple/Packages/OutwallKit/Sources/OutwallCore/TerritoriesViewModel.swift` and `apple/Packages/OutwallKit/Sources/OutwallUI/Views/TerritoriesView.swift` to add `remoteOnly`, `Toggle("Remote Only", ...)`, `Remote Only` badge, and one-click `Add Remote - Canada` / `Add Remote - US` presets when the matching slug is absent; update `FlareRowView.swift` and `JobDetailView.swift` to show `Remote` / `Hybrid` badges; add offline tests in `apple/Packages/OutwallKit/Tests/OutwallKitTests/ScoutHQParityTests.swift` and `OpenAPIClientContractTests.swift`.

## 7. Full CI Parity Verification

- [x] 7.1 Confirm all new and updated backend, web, and Apple tests run automatically under `.github/workflows/ci.yml` and `Makefile`, and run `make check`, `make web-check`, and `make apple-check` offline with zero live network calls.

## Workflow follow-up

- Sync delta specs (`ats-ingestion`, `territory-salary-filtering`, `expedition-api`, `scout-hq-web-app`, `apple-scout-hq-parity`) and archive `10-remote-territories` under `openspec/changes/archive/` after implementation and verification complete.
- Fill out `.github/pull_request_template.md` and merge `feat/10-remote-territories` via Pull Request (rebase and merge).
