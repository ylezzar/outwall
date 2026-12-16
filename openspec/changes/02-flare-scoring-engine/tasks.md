# Tasks

## 1. Database Schema, Migration & Config

- [x] 1.1 Add `pyyaml>=6.0.2` to `backend/pyproject.toml`, update `.gitignore` to exclude personal experience YAML files (`master_experience.yaml`, `*experience*.yaml`, `*experience*.yml`, `*resume*.yaml`, `*resume*.yml`), and extend `Settings` (`backend/src/outwall/config.py`) with `.env`-only LLM keys, default models, Ollama base URL, chunk size, and retry/backoff settings; verify `pip install -e ".[dev]"` and `Settings()` instantiation succeed cleanly.
- [x] 1.2 Add the `Dossier` SQLAlchemy model and additive Stage-3 columns on `UserJobState` (`landing_odds`, `notes`, `scoring_provider`, `scoring_model`, `scored_at`, `status_updated_at`, `last_expedition_id`) in `backend/src/outwall/models.py`, and update `run_expedition` in `backend/src/outwall/services/expedition.py` to populate `last_expedition_id`; verify `pytest tests/test_schema_and_seed.py` passes.
- [x] 1.3 Create Alembic migration `backend/alembic/versions/0002_dossier_and_flare_scoring.py` (SQLite `batch_alter_table` and Postgres compatible) and verify `alembic upgrade head` and `alembic downgrade 0001_initial_schema` round-trip cleanly against a temporary SQLite database.

## 2. Dossier Service & YAML Importer

- [x] 2.1 Add Pydantic v2 Dossier schemas (`WorkAuthorization`, `RoleArchetype`, `SkillCategory`, `VerifiedFact`, `NonExperienceGuardrail`, `DossierUpsertRequest`, `DossierAppendRequest`, `DossierYamlImportRequest`, `DossierResponse`) in `backend/src/outwall/schemas.py`; verify schema validation rejects malformed inputs.
- [x] 2.2 Implement `backend/src/outwall/services/dossier.py` providing user-scoped get/upsert/append (`append_to_dossier`) and safe `yaml.safe_load` parsing of runtime experience YAML (`master_experience.yaml` structures) with categorized skill preservation, flat skill sync, alias normalization, and recursive contact-PII stripping.
- [x] 2.3 Write unit tests (`backend/tests/test_dossier.py`) covering user-scoped CRUD, categorized skill preservation, append merging, verified facts, `do_not_claim`/`do_not_ask_again` guardrails, contact-PII stripping, and malformed YAML rejection, and verify `pytest tests/test_dossier.py` passes.

## 3. Pluggable Flare Scorer & Deterministic Hard-Rule Engine

- [x] 3.1 Define strict `FlareScoreOutput` Pydantic v2 schema, `BaseFlareScorer` ABC, typed transient/config/validation exceptions, prompt builder, and `SCORER_REGISTRY` in `backend/src/outwall/scoring/`.
- [x] 3.2 Implement all 5 pluggable scorer adapters (`gemini`, `openai`, `anthropic`, `ollama`, `manual_batch`) using `httpx` structured-output payloads and `.env`-only credentials.
- [x] 3.3 Implement deterministic hard-rule enforcer (`backend/src/outwall/scoring/hard_rules.py`) forcing `flare = "red"`, `landing_odds = "Skip"`, and `score <= 35` for US Citizenship/Clearance/ITAR dealbreakers, user-defined non-experience guardrails (title + mandatory vs. preferred section awareness), and `salary_status == "below_floor"` (preserving `unlisted` and `straddles_floor`).
- [x] 3.4 Implement chunked scoring orchestration (`backend/src/outwall/services/scoring.py`) with exponential retry/backoff, per-chunk commits, fault isolation, and unified batch score persistence (`pending_flare` -> `scored` while preserving `saved`/`applied`/`dismissed`).
- [x] 3.5 Write offline unit tests (`backend/tests/test_hard_rules.py`, `backend/tests/test_scoring_engine.py`) mocking all 5 providers via `httpx.MockTransport` and verifying structured validation, retry/backoff on transient `429`/`5xx`, chunk fault isolation, and all hard-rule edge cases; verify `pytest tests/test_hard_rules.py tests/test_scoring_engine.py` passes 100% offline.

## 4. REST API Endpoints, OpenAPI Export & Integration Tests

- [x] 4.1 Implement `backend/src/outwall/api/routes_dossier.py` (`GET /api/v1/dossier`, `PUT /api/v1/dossier`, `PATCH /api/v1/dossier`, `POST /api/v1/dossier/import-yaml`) and register the router in `backend/src/outwall/main.py`.
- [x] 4.2 Add `POST /api/v1/expeditions/{id}/score` to `backend/src/outwall/api/routes_expeditions.py`, and add `POST /api/v1/jobs/scores`, `PATCH /api/v1/jobs/{id}/status`, Stage-3 response fields, and `landing_odds` filtering to `backend/src/outwall/api/routes_jobs.py` and `schemas.py`.
- [x] 4.3 Write FastAPI `TestClient` offline integration tests (`backend/tests/test_scoring_api.py`) verifying end-to-end dossier YAML import, expedition creation, chunked mocked-LLM scoring, hard-rule Red Flare override, `manual_batch` + `POST /api/v1/jobs/scores` ingest, `PATCH /api/v1/jobs/{id}/status` + notes, and status preservation across re-expedition and re-scoring.
- [x] 4.4 Run full offline verification: `pytest` passes 100% offline across all existing and new tests, `ruff check` passes cleanly, Alembic upgrade/downgrade succeeds, and `python -m outwall.export_openapi` updates `docs/openapi.json` cleanly.
