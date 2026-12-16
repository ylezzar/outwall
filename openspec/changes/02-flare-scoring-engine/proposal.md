# Proposal

## Why

Stage 2 filtering (Slice 1) narrows raw ATS postings down to location, keyword, and salary-parity survivors (`pending_flare`), but users still need structured AI fit evaluation grounded in their verified experience and hard dealbreaker guardrails—along with support for automated LLM batch scoring, manual/agent score ingestion, and persistent triage actions (`saved`, `applied`, `dismissed`, `notes`).

## What Changes

Introduce **Slice 2 (`02-flare-scoring-engine`)** on top of Slice 1:

**In Scope:**
- Add user-scoped `dossiers` table via Alembic migration (`0002_dossier_and_flare_scoring.py`) and additive Stage-3 scoring/triage columns on `user_job_states` (`landing_odds`, `notes`, `scoring_provider`, `scoring_model`, `scored_at`, `status_updated_at`, `last_expedition_id`).
- Expose Dossier management endpoints: `GET /api/v1/dossier`, `PUT /api/v1/dossier`, and `POST /api/v1/dossier/import-yaml` (accepting runtime YAML text such as `master_experience.yaml`, stripping personal contact PII, and never committing personal experience YAML files to git).
- Implement a pluggable LLM Flare scorer interface (`backend/src/outwall/scoring/`) supporting `gemini`, `openai`, `anthropic`, `ollama`, and `manual_batch` with `.env`-only API keys and strict Pydantic v2 structured output (`score`, `flare`, `landing_odds`, `best_archetype`, `dealbreakers`, `why_fit`, `main_gap`, `resume_angle`).
- Implement deterministic hard-rule Red Flare enforcement: US Citizenship / Security Clearance / ITAR dealbreakers (unless satisfied by the user's Dossier `work_authorization`), user-defined non-experience guardrails, and `salary_status == "below_floor"` always trigger Red Flare (`flare = "red"`, `landing_odds = "Skip"`, capped score).
- Add scoring and triage endpoints: `POST /api/v1/expeditions/{id}/score` (chunked scoring of `pending_flare` jobs with exponential retry/backoff), `POST /api/v1/jobs/scores` (manual/agent batch score ingestion passing through the same validation and hard-rule pipeline), and `PATCH /api/v1/jobs/{id}/status` (`saved` / `applied` / `dismissed` + `notes`).
- Provide offline `pytest` unit and integration tests mocking all LLM responses/transports with zero live network calls, plus refreshed `docs/openapi.json`.

**Out of Scope (deferred to Slices 3–5):**
- Web PWA UI (`03-scout-hq-web-pwa`).
- Recurring background scheduler, async worker queue, and daily digest notifications (`04-scheduled-expeditions`).
- Native SwiftUI macOS/iOS client (`05-apple-native-swiftui`).
- Multi-user authentication/OAuth UI (Day 1 continues using `local-default`, with `user_id` FK scoping on `dossiers` and `user_job_states`).
- Tailored resume PDF or LaTeX generation.

## Capabilities

### New Capabilities
- `dossier-management`: User-scoped candidate dossier persistence, CRUD (`GET/PUT /api/v1/dossier`), and PII-sanitizing runtime YAML import (`POST /api/v1/dossier/import-yaml`) storing role archetypes, verified skills, work authorization, and non-experience guardrails.
- `flare-scoring-engine`: Pluggable LLM scoring providers (`gemini`, `openai`, `anthropic`, `ollama`, `manual_batch`), `.env`-only credential handling, strict Pydantic v2 structured output, deterministic hard-rule Red Flare enforcement, chunked retry/backoff execution, and offline mocked LLM tests.

### Modified Capabilities
- `expedition-api`: Add `POST /api/v1/expeditions/{id}/score`, `POST /api/v1/jobs/scores`, and `PATCH /api/v1/jobs/{id}/status`, and expose Stage-3 scoring/triage fields (`landing_odds`, `notes`, `scoring_provider`, `scoring_model`, `scored_at`, `status_updated_at`) and `landing_odds` filtering in job endpoints.

## Impact

- Extends `backend/src/outwall/` (ORM models, Alembic migration `0002_dossier_and_flare_scoring.py`, `scoring/` package, `services/dossier.py`, `services/scoring.py`, `services/expedition.py`, `api/routes_dossier.py`, `api/routes_expeditions.py`, `api/routes_jobs.py`, `schemas.py`, `config.py`, `main.py`).
- Adds `pyyaml` dependency to `backend/pyproject.toml` and updates `.gitignore` for personal experience YAML files.
- Adds offline mocked-LLM unit and integration tests under `backend/tests/` and updates `docs/openapi.json`.
