# Tasks

## 1. Backend Skeleton & Database Schema

- [x] 1.1 Initialize `backend/` Python 3.12+ project (`pyproject.toml`, `ruff`, `pytest`, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, httpx).
- [x] 1.2 Implement SQLAlchemy models and initial Alembic migration for shared tables (`companies`, `jobs`, `expeditions`) and user-scoped tables (`users`, `territories`, `user_job_states`).
- [x] 1.3 Add default seed loader (`seed/defaults.json`) populating `local-default` user, the 6 parity-calibrated territories, filter keywords, and curated company list (no personal PII).

## 2. ATS Connectors & Offline Fixtures

- [ ] 2.1 Implement `BaseConnector` interface, retry/rate-limit HTTP client (`httpx`), and `CONNECTOR_REGISTRY`.
- [ ] 2.2 Port and harden all 7 connectors (`apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`), including Apple multi-location merging and `Pay & Benefits` footer extraction.
- [ ] 2.3 Capture sanitized JSON response fixtures and write offline `pytest` unit tests for all 7 connectors.

## 3. Deterministic Territory, Keyword & Salary Engine

- [ ] 3.1 Implement territory matcher with Vancouver BC/WA and Washington DC disambiguation plus Workday placeholder location deferral.
- [ ] 3.2 Implement boundary-aware title exclusion filter and weighted keyword pre-scorer (`c++`, `dpdk`, `ebpf`, `5g`, etc.).
- [ ] 3.3 Implement multi-format base-salary extractor (`$X–$Y`, `between $X and $Y`, `X USD – Y USD`, `CA$X–$Y`) and currency parity evaluator (`below_floor`, `straddles_floor`, `meets_floor`, `unlisted`).
- [ ] 3.4 Write comprehensive unit tests covering territory edge cases, title boundaries, and all salary formats/policies.

## 4. REST API Endpoints & Integration Tests

- [ ] 4.1 Implement `/health`, `/api/v1/companies`, `/api/v1/companies/check`, and `/api/v1/territories` routes with Pydantic v2 schemas.
- [ ] 4.2 Implement `POST /api/v1/expeditions`, `GET /api/v1/expeditions/{id}`, `GET /api/v1/jobs`, `GET /api/v1/jobs/{id}`, and `GET /api/v1/jobs/pending-batch`.
- [ ] 4.3 Write FastAPI `TestClient` integration tests verifying end-to-end expedition runs using mocked ATS transports and export of `pending-batch` payloads.
- [ ] 4.4 Verify `pytest` passes 100% offline, `ruff check` passes cleanly, and OpenAPI JSON exports cleanly to `docs/openapi.json`.
