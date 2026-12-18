# Design

## Context

See [proposal.md](proposal.md) for the verified diagnostic findings (`bb.wd3.myworkdayjobs.com` returning `HTTP 429` with `cf-mitigated: challenge` and no `Retry-After` while `ciena.wd5.myworkdayjobs.com` returns `200 OK` from inside Docker, combined with `list_jobs()`/`fetch_detail()` retry amplification, persistent `httpx.Client` cookie accumulation, and redundant repeat-run detail fetches).

This change touches cross-cutting ingestion layers (`config.py`, `main.py`, `connectors/base.py`, `connectors/http_client.py`, `connectors/workday.py`, `services/expedition.py`, `api/routes_companies.py`) while keeping the OpenAPI 3.1 contract, database schema, Web PWA, and Apple native client untouched.

## Goals / Non-Goals

**Goals:**
- Isolate challenged or rate-limited Workday hosts without poisoning healthy Workday tenants on a single failure, while short-circuiting remaining Workday companies once multi-host throttling indicates domain-wide IP pressure.
- Eliminate retry amplification, cross-request cookie leakage, concurrent Workday detail bursts, and redundant repeat-run `fetch_detail()` calls.
- Preserve existing non-placeholder job locations and stored descriptions in SQLite across repeat expeditions.
- Keep all automated verification 100% offline using recorded/mocked fixtures in `make check` and CI.

**Non-Goals:**
- Bypassing, solving, or automating around Cloudflare challenges, CAPTCHAs, or bot gates.
- Persisting circuit-breaker state in SQLite/PostgreSQL or introducing Alembic migrations.
- Modifying OpenAPI schemas, `web/`, or `apple/` client code.

## Data Boundary & Schema Confirmation

- **Shared Ingestion Tables (`companies`, `jobs`):** `companies` stores `last_checked_at` and `last_error`; `jobs` stores deduplicated `(company_id, external_id)` postings, resolved `locations_json`/`location_raw`, and `description_text`. Reusing stored `description_text` and protecting resolved `locations_json` operates strictly on the shared `jobs` catalog.
- **User-Scoped Tables (`user_job_states`, `expeditions` via `user_id` FK):** Preserved `triage_status` values (`saved`, `applied`, `dismissed`, `scored`) and per-user expedition telemetry (`expeditions.stats_json.errors`) remain unchanged.
- **No Schema Changes:** Circuit-breaker and cooldown state live exclusively in memory on the app-scoped `PoliteHttpClient` (`app.state.http_client`). No Alembic migrations are needed.

## Decisions

### 1. Typed Connector Errors (`connectors/base.py`)
- Add three subclasses of `ConnectorError`:
  - `PortalChallengeError`: raised immediately when a response carries `cf-mitigated: challenge` (case-insensitive) on `403` or `429`. Never retried.
  - `RateLimitError`: raised when an HTTP `429` occurs without `retry_429` or after exhausting allowed retries.
  - `CircuitOpenError`: raised in `0ms` with `0` network calls when either the target host cooldown or the shared bucket circuit is open.
- **Alternative considered:** Encoding error categories via string parsing on `ConnectorError` messages. Rejected because typed subclasses allow `expedition.py` and `http_client.py` to abort detail loops deterministically without brittle string matching, while still formatting clear `str(exc)` messages for `companies.last_error` and `expeditions.stats_json.errors`.

### 2. Two-Tier In-Memory Circuit Breaker (`connectors/http_client.py`, `config.py`, `main.py`)
- Add settings in `Settings`:
  - `workday_min_interval_seconds: float = 2.5` (`OUTWALL_WORKDAY_MIN_INTERVAL_SECONDS`)
  - `workday_cooldown_seconds: float = 900.0` (`OUTWALL_WORKDAY_COOLDOWN_SECONDS`)
  - `workday_circuit_threshold: int = 2` (`OUTWALL_WORKDAY_CIRCUIT_THRESHOLD`)
- Wire these settings into `PoliteHttpClient(...)` in `main.py`.
- Maintain thread-safe in-memory state protected by `self._lock`:
  - `_host_cooldown_until: dict[str, float]` keyed by lowercase `urlparse(url).netloc`.
  - `_bucket_circuit_until: dict[str, float]` keyed by rate-limit bucket (e.g., `"myworkdayjobs.com"`).
  - `_bucket_failed_hosts: dict[str, dict[str, float]]` mapping `bucket -> {host: expiry_monotonic}`.
- **Execution flow inside `request_json(..., bypass_circuit: bool = False)`:**
  1. Before pacing/sending, if `not bypass_circuit`, check `_bucket_circuit_until[bucket] > now` or `_host_cooldown_until[host] > now`; if active, raise `CircuitOpenError` immediately with remaining seconds.
  2. Pace the request using `_wait_for_host_slot(url)` (without holding `_lock` across `_sleep` if possible, or honoring shared bucket interval).
  3. On response:
     - Check `cf-mitigated` header (`"challenge"` in header value, case-insensitive) on `403`/`429`: record host cooldown (`max(retry_after or 0.0, cooldown_seconds)` for Workday bucket, or `retry_after` if present for other hosts), register `host` in `_bucket_failed_hosts[bucket]` (pruning expired entries), open `_bucket_circuit_until[bucket]` if `len(active_failed_hosts) >= threshold`, and raise `PortalChallengeError` immediately (no retry).
     - On non-challenge `429`: apply the same Tier 1 + Tier 2 cooldown tracking when `bucket == "myworkdayjobs.com"` (or when `Retry-After` is set). If `not retry_429`, raise `RateLimitError` immediately.
     - On `2xx` JSON success: clear `host` from `_host_cooldown_until` and `_bucket_failed_hosts[bucket]` (if `bypass_circuit=True` probed a previously failed host and succeeded, it recovers cleanly).
- **Why two tiers instead of a single 1-strike domain breaker:** Diagnostic checks proved `bb.wd3` (`blackberry`) is challenged while `ciena.wd5` returns `200 OK`. A 1-strike domain breaker would starve 8 healthy Workday tenants because `blackberry` runs first alphabetically. Requiring `2` distinct failing Workday hosts isolates `bb.wd3` while still protecting against domain-wide throttling.
- **Alternative considered:** Persisting cooldowns in SQLite. Rejected to avoid schema migrations and keep recovery automatic on container restart as agreed.

### 3. Stateless Cookie Isolation & Workday Request Hygiene (`connectors/http_client.py`, `connectors/workday.py`)
- Disable cross-request cookie persistence in `PoliteHttpClient` by clearing cookies per request (or attaching an httpx response/request hook or passing empty `cookies={}` per request so `self._client.cookies` never accumulates `_cfuvid`, `__cf_bm`, or `PLAY_SESSION` across calls).
- Audit confirmed none of the 7 ATS connectors rely on cross-request cookies (`apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`).
- In `WorkdayConnector`:
  - Add `detail_fetch_max_workers: ClassVar[int | None] = 1`.
  - Send standard headers on all Workday CXS calls: `Origin: https://<tenant>.<wd>.myworkdayjobs.com`, `Referer: https://<tenant>.<wd>.myworkdayjobs.com/en-US/<site>`, and `Accept-Language: en-US,en;q=0.9`.
  - Pass `retry_429=False` in `_list_page()` and `fetch_detail()` as well as `check()`.
  - Extend `BaseConnector.check(self, *, bypass_circuit: bool = False)` (backward-compatible default) and forward `bypass_circuit` in `WorkdayConnector.check()`.

### 4. Single-Company Health Check Probe (`api/routes_companies.py`)
- In `POST /api/v1/companies/check`, compute `bypass_circuit = payload is not None and payload.company_ids is not None and len(payload.company_ids) == 1` and pass it to `connector.check(bypass_circuit=bypass_circuit)` (for connectors accepting `bypass_circuit`, or directly via `BaseConnector.check` signature).
- Bulk checks (`company_ids: null` or `len > 1`) keep `bypass_circuit=False`, so throttled Workday portals fail fast.

### 5. DB Detail Cache Reuse, Placeholder Protection & Serialized Abort (`services/expedition.py`)
- During `run_expedition()` for an existing `Job`:
  - Check whether existing `job.locations_json` is non-empty and not a placeholder (using `match_territories(job.locations_json, job.location_raw, territories).is_placeholder` or a shared `is_placeholder_location` helper from `outwall.filtering.territory`).
  - Similarly check if incoming `norm_job` only carries a placeholder location. If the DB already has non-placeholder resolved locations and `norm_job` is a placeholder, **do not overwrite** `job.locations_json` or `job.location_raw`.
  - When `job.description_text` is non-empty AND DB locations are resolved (non-placeholder), hydrate `norm_job.locations`, `norm_job.location_raw`, `norm_job.description_text`, `norm_job.salary_raw`, and `norm_job.detail_fetched = True` before calling `evaluate_pre_detail()`, eliminating redundant `fetch_detail()` calls on repeat runs.
- For `need_detail`:
  - Cap `worker_count` using `connector.detail_fetch_max_workers` when set (`effective_workers = min(max_workers, connector.detail_fetch_max_workers)`).
  - When `effective_workers == 1`, execute sequentially without a thread pool and break immediately on `RateLimitError`, `PortalChallengeError`, or `CircuitOpenError` (recording the error in `errors[f"{company.id}:{norm_job.external_id}"]` and skipping remaining `need_detail` items for that company while still evaluating already-hydrated `candidates_for_full_eval`).

## Failure Modes & Idempotency Guarantees

- **Partial Expedition Failure:** If `bb.wd3` fails `list_jobs()`, `errors["blackberry"]` and `company.last_error` are recorded, `session.commit()` persists the status, and remaining companies (`broadcom`, `ciena`, etc.) still execute. If `2` distinct Workday hosts fail, subsequent Workday companies fail fast with `CircuitOpenError` (`0` HTTP calls) while non-Workday connectors (`apple`, `amazon`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`) run normally.
- **Detail-Fetch Mid-Company Abort:** If a Workday detail call hits `429` or challenge, remaining `need_detail` jobs for that company are skipped immediately; jobs already hydrated from DB cache or earlier successful detail calls still finish Stage-2 evaluation and commit cleanly.
- **Idempotency:** Repeat expeditions preserve `saved`, `applied`, `dismissed`, and `scored` `UserJobState` rows, preserve non-placeholder `Job.locations_json`/`location_raw`, and skip redundant `fetch_detail()` calls for previously hydrated postings.
- **Restart Recovery:** In-memory cooldowns reset cleanly on process/container restart without stale DB locks.

## Risks / Trade-offs

- **[Risk] A specific tenant (e.g. `bb.wd3`) enforces a strict Cloudflare Managed Challenge on all automated HTTP clients.** -> **Mitigation:** Tier 1 isolates `bb.wd3` cleanly on 1 attempt per cooldown window without blocking `wd1`/`wd5` tenants; the user can disable `blackberry` via `PATCH /api/v1/companies/{id}` (`enabled: false`) in Scout HQ if it remains permanently challenged.
- **[Risk] Two distinct Workday tenants fail in one run, temporarily skipping remaining healthy Workday tenants for 15 minutes.** -> **Mitigation:** Configurable via `OUTWALL_WORKDAY_COOLDOWN_SECONDS` and `OUTWALL_WORKDAY_CIRCUIT_THRESHOLD`, plus single-company `POST /api/v1/companies/check` allows probing an individual tenant on demand.
- **[Risk] A job posting edits its description upstream after initial ingestion.** -> **Mitigation:** Workday requisition URLs/external IDs correspond to fixed requisitions; skipping `fetch_detail()` when `description_text` is already populated is standard and prevents chronic 429s.
