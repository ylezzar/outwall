# Spec Delta

## ADDED Requirements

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
