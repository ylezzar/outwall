# Design

## Context

See [proposal.md](./proposal.md) for motivation and scope. Slice 1 (`01-core-api-ingestion`) established the FastAPI backend, SQLite/Postgres-portable ORM models, 7 public ATS connectors, and deterministic Stage-2 filtering that writes `pending_flare` rows into `user_job_states`. Slice 2 builds Stage 3 (Dossier management, pluggable LLM Flare scoring, deterministic hard-rule Red Flare enforcement, manual/agent batch score ingest, and triage status/notes updates) directly on top of Slice 1's shared/user-scoped boundary.

## Goals / Non-Goals

**Goals:**
- Preserve strict separation between shared ingestion tables and user-scoped state (`user_id` FK).
- Support 5 pluggable scorer backends (`gemini`, `openai`, `anthropic`, `ollama`, `manual_batch`) behind a uniform interface using `httpx` so every provider can be tested offline via `httpx.MockTransport` without heavy vendor SDK dependencies or live network calls.
- Guarantee deterministic hard-rule Red Flare enforcement regardless of whether scores originate from an LLM provider or manual/agent batch submission (`POST /api/v1/jobs/scores`).
- Ensure chunked scoring is resilient to transient rate limits/errors and idempotent across retries and re-runs.

**Non-Goals:**
- Asynchronous distributed queues (Celery/Redis) — deferred to Slice 4 (`04-scheduled-expeditions`); Slice 2 runs synchronous chunked scoring bounded by `chunk_size` and `max_jobs`.
- Multi-user auth/JWT login UI — Slice 2 continues scoping via `get_current_user_id` (`local-default` on Day 1) while enforcing `user_id` FKs in schema and queries.

## Decisions

### 1. Data Model Separation (Shared Ingestion vs. User-Scoped State)
- **Shared Ingestion tables (unchanged structure):**
  - `companies`: tracked ATS portals.
  - `jobs`: deduplicated job postings `(company_id, external_id)`.
  - `expeditions`: ingestion run log; `stats_json["scoring"]` records the latest Stage-3 scoring summary (`provider`, `model`, `attempted`, `scored`, `failed`, `green`, `amber`, `red`, `hard_rule_overrides`, `chunks_processed`, `errors`, `scored_at`) without requiring extra columns on `expeditions`.
- **User-Scoped tables (`user_id` FK referencing `users.id` with `ON DELETE CASCADE`):**
  - **NEW `dossiers` table:**
    - `id` (`String(36)` PK), `user_id` (`String(128)` FK -> `users.id`, `UNIQUE`, indexed), `headline` (`String(255)`), `summary` (`Text`), `work_authorization_json` (`JSON`), `role_archetypes_json` (`JSON`), `skills_json` (`JSON` categorized `SkillCategory` list), `verified_skills_json` (`JSON` flat deduplicated list synced with `skills_json`), `experience_highlights_json` (`JSON`), `verified_facts_json` (`JSON` appendable `VerifiedFact` bullets/details), `non_experience_guardrails_json` (`JSON` with `do_not_claim` / `do_not_ask_again` flags), `source_format` (`String(32)`, `"json" | "yaml"`), `created_at` (`DateTime(timezone=True)`), `updated_at` (`DateTime(timezone=True)`).
  - **EXTENDED `user_job_states` table (additive columns via Alembic `0002_dossier_and_flare_scoring.py`):**
    - `landing_odds` (`String(16)`, nullable — `"High" | "Stretch" | "Skip"`),
    - `notes` (`Text`, nullable),
    - `scoring_provider` (`String(32)`, nullable),
    - `scoring_model` (`String(128)`, nullable),
    - `scored_at` (`DateTime(timezone=True)`, nullable),
    - `status_updated_at` (`DateTime(timezone=True)`, nullable),
    - `last_expedition_id` (`String(36)` FK -> `expeditions.id` `ON DELETE SET NULL`, nullable, indexed).
- **Rationale:** Keeping `dossiers` and all scoring/triage fields user-scoped means multiple users can evaluate the same shared `jobs` against completely different archetypes, work authorizations, salary floors, and guardrails with zero table redesign. Updating `run_expedition` to set `last_expedition_id` lets `POST /api/v1/expeditions/{id}/score` target the exact `pending_flare` rows touched by that expedition (with a fallback to `Job.company_id IN expedition.company_ids_json` for rows created prior to Slice 2).

### 2. Runtime YAML Dossier Import & PII Stripping
- **Decision:** Accept `yaml_content: str` in a JSON body (`DossierYamlImportRequest`) parsed strictly via `yaml.safe_load` (`PyYAML`), rather than accepting a server filesystem path or multipart upload.
- **Why:** Passing raw YAML text in JSON keeps the OpenAPI 3.1 contract uniform across Web PWA, CLI scripts, and SwiftUI, and avoids path-traversal risks from reading arbitrary local files on the API server.
- **Normalization & PII Stripping:**
  - Recursively strip contact/PII keys (`email`, `phone`, `phone_number`, `mobile`, `address`, `street`, `postal_code`, `zip`, `ssn`, `sin`, `dob`, `date_of_birth`, `contact`, `personal_info`, `links`, `urls` when personal contact) before mapping into normalized Dossier fields.
  - Tolerantly map common experience YAML shapes (e.g., `role_archetypes` / `archetypes`, flat or categorized `skills` / `verified_skills`, `work_authorization` / `authorization`, `experience` / `experience_highlights`, `guardrails` / `non_experience_guardrails` as plain strings or structured `{term, reason, require_mandatory_context}` entries).
  - Add `.gitignore` rules (`master_experience.yaml`, `*experience*.yaml`, `*experience*.yml`, `*resume*.yaml`, `*resume*.yml`) so personal runtime YAML files are never committed.

### 3. Pluggable LLM Scorer Interface (`httpx`-First) & `.env`-Only Secrets
- **Decision:** Implement `BaseFlareScorer` and `SCORER_REGISTRY` (`gemini`, `openai`, `anthropic`, `ollama`, `manual_batch`) using `httpx.Client` against each vendor's native JSON/tool-use REST endpoint rather than pulling in 4 vendor SDK packages.
- **Why:**
  - Single HTTP transport abstraction (`httpx.Client`) makes offline mocking uniform and deterministic across all providers via `httpx.MockTransport`.
  - Enforces strict structured JSON output per provider:
    - `gemini`: `generativelanguage.googleapis.com` `generateContent` with `generationConfig.responseMimeType = "application/json"` and `responseSchema`.
    - `openai`: `api.openai.com/v1/chat/completions` with `response_format: {type: "json_schema", json_schema: {strict: true, ...}}`.
    - `anthropic`: `api.anthropic.com/v1/messages` with a forced `tool_choice` (`submit_flare_scores`) JSON schema.
    - `ollama`: `<OUTWALL_OLLAMA_BASE_URL>/api/chat` with `stream: false` and `format` JSON schema.
    - `manual_batch`: in-process sentinel provider performing zero network calls (`POST /api/v1/expeditions/{id}/score` returns `awaiting_manual_scores` with pending job IDs; scores arrive via `POST /api/v1/jobs/scores`).
- **Secrets Policy:** API keys (`OUTWALL_GEMINI_API_KEY`/`GEMINI_API_KEY`, `OUTWALL_OPENAI_API_KEY`/`OPENAI_API_KEY`, `OUTWALL_ANTHROPIC_API_KEY`/`ANTHROPIC_API_KEY`) live only in `Settings` loaded from `.env`/environment. Request bodies never accept API keys, DB models never store them, and exception/HTTP error strings never echo secret values.

### 4. Strict Output Validation & Deterministic Hard-Rule Enforcement
- **Strict Schema (`FlareScoreOutput`):** `score` (`0..100`), `flare` (`"green" | "amber" | "red"`), `landing_odds` (`"High" | "Stretch" | "Skip"`), `best_archetype` (`min_length=1`), `dealbreakers` (`list[str]`), `why_fit` (`min_length=1`), `main_gap` (`min_length=1`), `resume_angle` (`min_length=1`).
- **Shared Post-Enforcement (`apply_hard_rules`):** Invoked identically on every LLM-returned verdict and every entry submitted to `POST /api/v1/jobs/scores`:
  1. **Citizenship / Clearance / ITAR:** Boundary-aware regexes detect explicit US citizenship, active/eligible security clearance (Secret, Top Secret, TS/SCI, Q/L), or ITAR/EAR US-person requirements while ignoring standard EEO disclaimers and false-positive phrases like `"corporate citizen"`. Checked against `dossier.work_authorization` flags (`us_citizen`, `canadian_citizen`, `us_work_authorized`, `canada_work_authorized`, `security_clearances`, `itar_eligible`).
  2. **Non-Experience Guardrails:** Matches configured guardrail terms (handling special symbols like `C++` via boundary logic consistent with Slice 1). When `require_mandatory_context=True` (default), matches if the term appears in the job `title` or in a mandatory/minimum/required section (and NOT solely under preferred/nice-to-have sections). When `require_mandatory_context=False`, matches anywhere in title/description.
  3. **Salary Below Floor:** Checks `state.salary_status == "below_floor"` (and never triggers on `unlisted`, `straddles_floor`, or `meets_floor`).
  4. **Override Invariant:** When any hard rule fires, `flare` is forced to `"red"`, `landing_odds` is forced to `"Skip"`, `score` is capped at `min(score, 35)`, and deduplicated human-readable reason strings are appended to `dealbreakers`.

### 5. Failure Modes, Retry/Backoff, and Idempotency Guarantees
- **Chunking & Retry/Backoff:**
  - `POST /api/v1/expeditions/{id}/score` partitions target `pending_flare` jobs into chunks of `chunk_size` (default `5`, bounded `1..25`).
  - Transient errors (`429`, `500..599`, `httpx.TimeoutException`/`TransportError`, invalid JSON or Pydantic validation failure on provider payload) trigger exponential backoff (`backoff_base_seconds * 2**attempt`, up to `max_retries`). Sleep function is injectable (`0.0` in tests).
  - Non-transient configuration/auth errors (`401`/`403`/missing API key) fail fast without wasteful retries.
- **Fault Isolation & Partial Persistence:**
  - Database commits occur after each successful chunk. If chunk 2 fails after all retries, chunk 1 remains `scored`, chunk 2 jobs remain `pending_flare` (eligible for future re-run), and the chunk error is captured in `errors` and `expeditions.stats_json["scoring"]`.
- **Idempotency:**
  - `PUT /api/v1/dossier` and `POST /api/v1/dossier/import-yaml`: single row per `user_id`; repeated calls update the existing record in place.
  - `POST /api/v1/expeditions/{id}/score`: queries only `triage_status == "pending_flare"` (unless `include_already_scored` is explicitly requested in future); re-running after a partial failure scores only the remaining unscored jobs without touching `saved`/`applied`/`dismissed` items.
  - `POST /api/v1/jobs/scores`: re-submitting scores overwrites Stage-3 score columns idempotently, transitions `pending_flare` -> `scored`, and **preserves** `saved`, `applied`, and `dismissed` statuses.
  - `PATCH /api/v1/jobs/{id}/status`: sets explicit `triage_status` (`saved` | `applied` | `dismissed`) and/or `notes` and stamps `status_updated_at`.

## Risks / Trade-offs

- **Prompt token limits on large JDs:** Long Workday/Apple job descriptions across a chunk could exceed smaller local model context windows. → **Mitigation:** Truncate each job's `description_text` in the prompt to a bounded window (e.g. 6,000 chars, preserving salary/qualification sections) while running hard-rule enforcement against the full stored `description_text`.
- **Synchronous scoring request duration:** Scoring 25+ jobs in one HTTP request can take 15–60s against live LLMs. → **Mitigation:** Bound `max_jobs` per call (default `25`, max `100`), commit per chunk so work isn't lost on timeout, and defer background job queues to Slice 4.
- **Hard-rule false positives on clearance/citizenship phrasing:** Mentions like `"U.S. work authorization"` or `"equal opportunity employer regardless of citizenship"` could falsely trigger Red Flare. → **Mitigation:** Exclude EEO boilerplate lines and `"corporate citizen"` before running positive requirement patterns, and cover edge cases with unit tests.

## Migration Plan

1. Add Alembic revision `0002_dossier_and_flare_scoring.py` creating `dossiers` and altering `user_job_states` using `op.batch_alter_table` for SQLite compatibility while remaining Postgres-native.
2. Rollback via `alembic downgrade 0001_initial_schema` drops `dossiers` and removes the additive `user_job_states` columns and `last_expedition_id` foreign key/index cleanly.
