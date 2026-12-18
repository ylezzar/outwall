# Proposal

## Why

Scheduled and manual expeditions across Outwall's 9 tracked Workday portals (`blackberry`, `broadcom`, `ciena`, `cisco`, `f5`, `hpe`, `marvell`, `nvidia`, `samsung`) have been failing with `HTTP 429` errors and taking over 6 minutes. Live diagnostics inside the Docker container revealed why: `bb.wd3.myworkdayjobs.com` (`blackberry`, always run first alphabetically) returns `HTTP 429` with `cf-mitigated: challenge` and no `Retry-After` header while `wd5` portals like `ciena` still return `200 OK`; meanwhile `WorkdayConnector.list_jobs()` and `fetch_detail()` still retry `429`s (`max_retries=3`), `run_expedition()` overwrites resolved Workday locations with `"3 Locations"` placeholders and re-fetches `fetch_detail()` on already-ingested jobs, and the app-scoped `httpx.Client` accumulates stale Cloudflare/Workday session cookies indefinitely across runs.

## What Changes

Introduce **07-workday-connector-resilience** — compliant rate-limit/challenge handling, two-tier in-memory circuit breaking, stateless request hygiene, and DB detail-cache reuse for Workday and expedition ingestion without any bot-gate bypassing or breaking API changes:

**In Scope:**
- **Typed Challenge, Rate-Limit, and Circuit-Open Errors:** Detect `cf-mitigated: challenge` responses (`429` or `403`) and raise `PortalChallengeError`, `RateLimitError`, or `CircuitOpenError` (subclasses of `ConnectorError`) without ever retrying or bypassing challenges.
- **Two-Tier In-Memory Circuit Breaker & Cooldown (`PoliteHttpClient`):**
  - **Tier 1 (Per-Host Cooldown):** Fail fast on `429` / challenge for any Workday host (`retry_429=False` across `check`, `list_jobs`, and `fetch_detail`) and open a host-scoped cooldown (`max(Retry-After, OUTWALL_WORKDAY_COOLDOWN_SECONDS)`, default `900s`) so one challenged tenant (`bb.wd3`) never blocks healthy `wd1`/`wd5` tenants.
  - **Tier 2 (Shared Domain Circuit Breaker):** Track distinct failing `*.myworkdayjobs.com` hosts within the cooldown window; once `OUTWALL_WORKDAY_CIRCUIT_THRESHOLD` (`2`) distinct Workday hosts fail, open the shared `myworkdayjobs.com` circuit for `900s` so remaining Workday companies short-circuit immediately with zero extra HTTP requests.
- **Single-Company Health Probe Exception (`POST /api/v1/companies/check`):** Allow an explicit single-company check (`company_ids` containing exactly 1 company) to bypass an active circuit/host cooldown to probe that host once (`retry_429=False`), clearing that host's cooldown on `200 OK`, while bulk checks (`company_ids: null` or `len > 1`) and expeditions strictly honor the circuit breaker.
- **Workday Request Hygiene & Serialized Pacing:** Remove cross-request cookie accumulation on `PoliteHttpClient` (stateless cookie handling), send standard `Origin`, `Referer`, and `Accept-Language` headers on Workday CXS requests, raise default Workday pacing (`OUTWALL_WORKDAY_MIN_INTERVAL_SECONDS=2.5`), and serialize Workday detail fetches (`detail_fetch_max_workers=1`) with immediate abort of remaining detail calls for a company on `RateLimitError`, `PortalChallengeError`, or `CircuitOpenError`.
- **Persisted Detail Cache Reuse & Placeholder Location Protection (`run_expedition`):** Never overwrite non-placeholder resolved `job.locations_json` / `job.location_raw` with placeholder strings (e.g., `"3 Locations"`), and hydrate `NormalizedJob` from persisted `job.description_text` + resolved `locations_json` before `evaluate_pre_detail` so repeat expeditions skip redundant `fetch_detail()` calls.
- **Offline Verification & CI Coverage:** Add comprehensive offline mocked tests in `backend/tests/test_connectors.py` and `backend/tests/test_api_integration.py` executed automatically by `make check` and `.github/workflows/ci.yml`.

**Out of Scope:**
- Bypassing, solving, or waiting out Cloudflare challenges, CAPTCHAs, proof-of-work gates, headless browser scraping, or proxy/IP rotation.
- Persisting circuit-breaker or cooldown state in SQLite/PostgreSQL (in-memory on `PoliteHttpClient` only; zero Alembic migrations).
- Breaking changes to OpenAPI 3.1 contracts, `web/`, or `apple/` clients.
- Adding new ATS connector types or modifying Stage-3 Flare scoring or resume tailoring.

## Capabilities

### New Capabilities
<!-- None: extends existing ats-ingestion reliability behavior without introducing a separate capability. -->

### Modified Capabilities
- `ats-ingestion`: Add Cloudflare challenge fail-fast detection, two-tier in-memory Workday circuit breaking with single-company health-check probe semantics, stateless HTTP cookie hygiene with serialized Workday detail fetching, and persisted DB detail reuse with placeholder location preservation.

## Impact

- **Backend Connectors & Config:** `backend/src/outwall/config.py`, `backend/src/outwall/main.py`, `backend/src/outwall/connectors/base.py`, `backend/src/outwall/connectors/http_client.py`, `backend/src/outwall/connectors/workday.py`.
- **Expedition Service & Company Check Endpoint:** `backend/src/outwall/services/expedition.py`, `backend/src/outwall/api/routes_companies.py`.
- **Database & API Contracts:** Zero schema changes, zero Alembic migrations, and zero OpenAPI/Web/Apple contract drift.
- **Offline Test Suites:** `backend/tests/test_connectors.py` and `backend/tests/test_api_integration.py`, verified by `make check` and `.github/workflows/ci.yml`.
