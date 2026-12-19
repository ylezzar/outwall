# flare-scoring-engine Specification

## Purpose

Evaluate Stage-2 job survivors (`pending_flare`) against a user's Dossier using a pluggable LLM scoring registry (`gemini`, `openai`, `anthropic`, `ollama`, `manual_batch`), strict structured output validation, deterministic hard-rule Red Flare guardrails, chunked retry/backoff execution, and offline mocked-LLM verification.

## Requirements

### Requirement: Pluggable LLM Scorer Registry and Environment-Only Secrets
The system SHALL provide a pluggable scorer interface and registry supporting `gemini`, `openai`, `anthropic`, `ollama`, and `manual_batch`, reading cloud provider API keys exclusively from `.env` / environment configuration (never from API request payloads, database columns, or response logs). Local `ollama` SHALL use a configurable base URL without an API key, and `manual_batch` SHALL perform zero outbound network requests.

#### Scenario: Unsupported scoring provider is rejected
- **WHEN** a client requests scoring with an unrecognized provider name (e.g., `"unknown-llm"`)
- **THEN** the API MUST return `422 Unprocessable Entity` listing the supported providers

#### Scenario: Missing cloud provider API key fails cleanly without leaking secrets
- **WHEN** a client requests scoring with `gemini`, `openai`, or `anthropic` while the corresponding environment API key is unset
- **THEN** the service MUST abort before making external requests and return `400 Bad Request` identifying the missing environment variable name without exposing any secret values

#### Scenario: Local Ollama and manual batch providers operate without cloud API keys
- **WHEN** no cloud API keys are configured and a client selects `ollama` (against a mocked or local endpoint) or `manual_batch`
- **THEN** both providers MUST run without requiring cloud API credentials

### Requirement: Strict Pydantic Structured Flare Output
Every job score produced by an LLM provider or submitted via batch ingest MUST validate strictly against the structured Flare output schema containing:
- `score`: integer from `0` to `100`
- `flare`: `"green" | "amber" | "red"`
- `landing_odds`: `"High" | "Stretch" | "Skip"`
- `best_archetype`: non-empty string
- `dealbreakers`: list of strings
- `why_fit`: non-empty string
- `main_gap`: non-empty string
- `resume_angle`: non-empty string

#### Scenario: Structured outputs from all automated providers parse cleanly
- **WHEN** mocked responses from `gemini`, `openai`, `anthropic`, and `ollama` return valid structured JSON matching the schema
- **THEN** each response MUST validate into the structured Flare output and persist to `user_job_states`

#### Scenario: Out-of-range or invalid enum fields fail strict validation
- **WHEN** a provider response or batch submission contains `score: 105`, `flare: "blue"`, `landing_odds: "Maybe"`, or missing required explanation fields
- **THEN** strict schema validation MUST reject the payload and never persist partial or unvalidated scoring fields

### Requirement: Deterministic Hard-Rule Red Flare Enforcement
Before persisting any score, the system SHALL enforce deterministic hard rules against the job posting and Dossier: unfulfilled US Citizenship/Clearance/ITAR requirements, matched `non_experience_guardrails`, and `salary_status == "below_floor"` (never `unlisted` or `straddles_floor`). Any triggered rule MUST force `flare = "red"`, `landing_odds = "Skip"`, `score <= 35`, and append reasons to `dealbreakers`.

#### Scenario: Citizenship, clearance, or ITAR requirement overrides optimistic LLM verdict
- **WHEN** an LLM or agent submits `score: 88`, `flare: "green"`, `landing_odds: "High"` for a role whose description requires `"Active TS/SCI security clearance"` or `"Must be a U.S. citizen"` or `"ITAR compliance (U.S. Person required)"` and the user's Dossier lacks those authorizations
- **THEN** hard-rule enforcement MUST override the result to `flare = "red"`, `landing_odds = "Skip"`, `score <= 35`, and record the authorization dealbreaker in `dealbreakers`

#### Scenario: Non-experience guardrail triggers on mandatory requirements but not preferred-only mentions
- **WHEN** the user's Dossier defines a non-experience guardrail `"CUDA kernel development"` with mandatory-context matching enabled, and an LLM returns Green Flare for two jobs: Job A lists `"5+ years CUDA kernel development"` under Minimum Qualifications, while Job B mentions `"CUDA familiarity is a nice-to-have"` only under Preferred Qualifications
- **THEN** Job A MUST be overridden to `flare = "red"`, `landing_odds = "Skip"`, `score <= 35`, while Job B MUST preserve the LLM verdict

#### Scenario: Below-floor salary forces Red Flare while unlisted salary is preserved
- **WHEN** an LLM returns `score: 85`, `flare: "green"`, `landing_odds: "High"` for a job with `salary_status == "below_floor"` and for a job with `salary_status == "unlisted"`
- **THEN** the `below_floor` job MUST be overridden to `flare = "red"`, `landing_odds = "Skip"`, `score <= 35`, while the `unlisted` job MUST retain `flare = "green"` and `landing_odds = "High"`

### Requirement: Chunked Execution with Exponential Retry and Backoff
Automated scoring runs SHALL process `pending_flare` jobs in configurable chunks (default 5, max 25), retry transient provider failures (HTTP `429`, HTTP `5xx`, request timeouts, and malformed JSON outputs) with exponential backoff up to the configured retry limit, commit results after each completed chunk, and isolate permanent chunk failures so prior and subsequent chunks still persist.

#### Scenario: Transient HTTP 429 succeeds on retry with backoff
- **WHEN** a mocked LLM transport returns HTTP `429` on the first request for a chunk and HTTP `200` with valid structured scores on the second request
- **THEN** the scorer MUST retry with exponential backoff, succeed on the retry, and persist all scores in the chunk

#### Scenario: Persistent chunk failure does not abort remaining chunks
- **WHEN** a 10-job batch is scored with `chunk_size = 5` and chunk 1 fails permanently across all retries while chunk 2 succeeds
- **THEN** chunk 1 jobs MUST remain in `pending_flare` with the chunk error recorded in telemetry, and chunk 2 jobs MUST persist as `scored`

### Requirement: Offline Mocked LLM Test Suite
All automated unit and integration tests for Dossier management, Flare scoring providers, hard-rule enforcement, retry/backoff, and REST endpoints MUST run completely offline using mocked LLM HTTP transports and test fixtures with zero live LLM API calls or real credentials.

#### Scenario: Complete scoring test suite passes with outbound network mocked
- **WHEN** `pytest` executes across the scoring unit and integration test suites offline
- **THEN** all 5 provider modes (`gemini`, `openai`, `anthropic`, `ollama`, `manual_batch`), hard-rule overrides, retry/backoff paths, and API endpoints MUST pass without making any real network calls

### Requirement: Structured Rate-Limit, Retry-After, and Quota-Exhaustion Classification
HTTP scorer adapters SHALL preserve `status_code`, parsed `retry_after_seconds` (supporting integer-seconds and HTTP-date `Retry-After` headers), and `is_quota_exhausted` classification on `ScorerTransientError` for HTTP `429` and `5xx` responses.

#### Scenario: HTTP 429 and 503 responses expose parsed Retry-After and quota flags
- **WHEN** a mocked LLM provider returns HTTP `429` with `Retry-After: 30` or a body indicating `RESOURCE_EXHAUSTED` / daily quota exhaustion, or returns HTTP `503`
- **THEN** the raised `ScorerTransientError` MUST carry `status_code`, parsed `retry_after_seconds`, and `is_quota_exhausted == true` for quota-exhausted responses

### Requirement: Configurable Pacing and Ordered Provider/Model Fallback Chain
The scoring engine SHALL resolve an ordered list of `(provider, model)` candidates from `OUTWALL_SCORING_FALLBACK_CHAIN` (defaulting to the primary configured provider and model), skip candidates lacking required credentials with explicit telemetry, and expose non-secret chain metadata.

#### Scenario: Fallback chain skips uncredentialed targets and orders valid targets
- **WHEN** `OUTWALL_SCORING_FALLBACK_CHAIN` lists `gemini:gemini-2.5-flash,openai:gpt-4o-mini,ollama:llama3.1:8b` and `OPENAI_API_KEY` is unset while `GEMINI_API_KEY` is set
- **THEN** chain resolution MUST keep `gemini:gemini-2.5-flash` and `ollama:llama3.1:8b` in order, skip `openai:gpt-4o-mini` with a non-secret reason, and never leak API keys in logs or summaries

### Requirement: Deterministic Two-Tier Experience-Level Guardrails
For newly scored jobs, the scoring engine SHALL include the candidate's `effective_years_of_experience`, `yoe_green_max_years`, and `yoe_amber_max_years` in the scoring prompt when known, and SHALL enforce deterministic two-tier YoE rules before persisting any score: capping `green` to `amber` (`Stretch`, `score <= 74`) inside the Amber band and forcing `red` (`Skip`, `score <= 35`) above the Amber ceiling, with Red rules taking precedence over Amber caps.

#### Scenario: Mandatory experience within Green stretch preserves Green Flare
- **WHEN** a candidate has `effective_years_of_experience == 6`, `yoe_green_max_overage == 2`, `yoe_amber_max_overage == 4` and an LLM returns `green` (`score: 88`) for a role requiring `"8+ years of experience"` or `"7–10 years of software engineering experience"` (lower bound `7`)
- **THEN** deterministic YoE enforcement MUST NOT trigger and MUST preserve `flare = "green"`, `landing_odds = "High"`, and `score = 88`

#### Scenario: Mandatory experience in Amber band caps Green Flare to Amber
- **WHEN** a candidate has `effective_years_of_experience == 6`, `yoe_green_max_overage == 2`, `yoe_amber_max_overage == 4` and an LLM returns `green` (`score: 88`, `landing_odds: "High"`) for a role requiring `"9+ years"` or `"10+ years of software engineering experience"`
- **THEN** the engine MUST downgrade the result to `flare = "amber"`, `landing_odds = "Stretch"`, `score <= 74`, append an experience-gap explanation to `main_gap`, set `hard_rule_triggered = true`, and record the reason in `hard_rule_reasons`, while leaving already-`amber` or already-`red` verdicts unchanged

#### Scenario: Mandatory experience above Amber ceiling forces Red Flare
- **WHEN** a candidate has `effective_years_of_experience == 6`, `yoe_green_max_overage == 2`, `yoe_amber_max_overage == 4` and an LLM returns `green` or `amber` (`score: 80`) for a role requiring `"11+ years"` or `"12+ years of industry experience"`
- **THEN** deterministic enforcement MUST override the result to `flare = "red"`, `landing_odds = "Skip"`, `score <= 35`, set `hard_rule_triggered = true`, and append the experience dealbreaker to `dealbreakers` and `hard_rule_reasons`

#### Scenario: Preferred-only mentions and company history do not trigger YoE rules
- **WHEN** a job lists `"12+ years of distributed systems"` only under `Preferred Qualifications` (or with a nice-to-have/bonus cue) or mentions `"For over 15 years, Acme Corp has delivered networking products"`
- **THEN** deterministic YoE extraction MUST ignore those lines and preserve the LLM's `green` verdict

#### Scenario: Degree-equivalency tracks resolve against candidate education
- **WHEN** a candidate holds an `M.A.Sc.` degree with `effective_years_of_experience == 6` (`green <= 8`, `amber <= 10`) and Job A requires `"BS + 10 years, MS + 8 years, or PhD + 5 years"` while Job B requires `"BS + 12 years or MS + 10 years"`
- **THEN** Job A MUST resolve to `8` years and preserve `green`, while Job B MUST resolve to `10` years and cap a `green` verdict to `amber`

#### Scenario: Red hard rules take precedence over Amber experience cap
- **WHEN** an LLM returns `green` (`score: 88`) for a role requiring both `"10+ years of experience"` (Amber band) and `"Active TS/SCI security clearance"` (Red hard rule) for a candidate without clearance
- **THEN** the engine MUST enforce `flare = "red"`, `landing_odds = "Skip"`, `score <= 35`, and include the clearance dealbreaker in `dealbreakers`

#### Scenario: Missing effective YoE skips deterministic YoE gating safely
- **WHEN** the candidate's dossier has `effective_years_of_experience == null`
- **THEN** scoring prompts MUST omit numeric YoE bounds and deterministic YoE rules MUST NOT trigger or alter the LLM verdict
