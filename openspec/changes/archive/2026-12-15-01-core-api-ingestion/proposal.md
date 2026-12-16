# Proposal

## Why

Filtering hundreds of raw job postings manually across multi-region career portals wastes hours every week and still misses hidden disqualifiers (compensation below regional cost-of-living parity, off-target domains, or closed/duplicate requisitions). A standalone, API-first backend is needed as the shared foundation for Outwall's Web (PWA), macOS, and iOS clients—keeping company ATS ingestion shared while isolating user-specific territories, salary floors, and evaluations.

## What Changes

Introduce **Slice 1 (`01-core-api-ingestion`)**: the core FastAPI service, SQLAlchemy + Alembic database schema, 7 public ATS connectors, deterministic Stage-2 filtering/salary-parity engine, and REST endpoints to manage companies, territories, expeditions, and pending triage batches.

**In Scope:**
- FastAPI application skeleton (`backend/`) with OpenAPI 3.1 schema and `/health` endpoint.
- SQLite-first, Postgres-compatible schema separating shared catalog tables (`companies`, `jobs`, `expeditions`) from user-scoped tables (`users`, `territories`, `user_evaluations`, `applications`).
- Hardened async/sync public ATS connectors (`apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`) with recorded JSON fixture tests.
- Deterministic territory matcher, title/keyword pre-scorer, and multi-format base-salary extractor + parity floor evaluator.
- REST endpoints for companies, territories, expeditions (trigger + funnel telemetry), jobs query, and pending-batch export.

**Out of Scope (deferred to Slices 2–5):**
- Automated LLM scoring / Flare classification worker (`02-flare-scoring-engine`).
- React/Vite PWA frontend (`03-scout-hq-web-pwa`).
- Recurring background scheduler / digest notifications (`04-scheduled-expeditions`).
- Native SwiftUI macOS/iOS app (`05-apple-native-swiftui`).
- Multi-user OAuth/JWT login UI (Day 1 uses a single seeded local `default` user; schema carries `user_id` FK from day one).

## Capabilities

### New Capabilities
- `ats-ingestion`: Fetch, normalize, deduplicate, and health-check job postings from 7 public ATS adapters (`apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`).
- `territory-salary-filtering`: Match postings to configured target territories (disambiguating cities like Vancouver BC vs. Vancouver WA), apply title/keyword pre-filters, and extract/evaluate regional minimum base salary floors.
- `expedition-api`: Expose REST + OpenAPI 3.1 endpoints for managing companies, territories, expedition runs, funnel telemetry, job queries, and exporting Stage-2 survivors for scoring.

### Modified Capabilities

## Impact

- Creates `backend/` Python package, Alembic migrations, OpenAPI schema, and `pytest` fixture suite.
- Establishes the frozen API contract that future Web (PWA) and SwiftUI clients will consume.
