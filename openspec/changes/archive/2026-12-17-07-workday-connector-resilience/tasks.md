# Tasks

## 1. Configuration and Typed Connector Errors

- [x] 1.1 Add `workday_min_interval_seconds: float = 2.5`, `workday_cooldown_seconds: float = 900.0`, and `workday_circuit_threshold: int = 2` to `Settings` in `backend/src/outwall/config.py`, and wire them into `PoliteHttpClient(...)` in `backend/src/outwall/main.py`; verify settings load defaults cleanly via unit check.
- [x] 1.2 Add `PortalChallengeError`, `RateLimitError`, and `CircuitOpenError` subclasses of `ConnectorError`, plus `BaseConnector.detail_fetch_max_workers: ClassVar[int | None] = None` and `bypass_circuit: bool = False` on `BaseConnector.check()`, in `backend/src/outwall/connectors/base.py` (and re-export in `backend/src/outwall/connectors/__init__.py`); verify imports and existing connector tests pass.

## 2. PoliteHttpClient Stateless Cookies, Challenge Detection & Two-Tier Circuit Breaker

- [x] 2.1 Implement stateless cookie isolation in `backend/src/outwall/connectors/http_client.py` so `Set-Cookie` headers from one response never attach `Cookie` headers to subsequent requests, and verify with an offline `httpx.MockTransport` test in `backend/tests/test_connectors.py`.
- [x] 2.2 Implement `cf-mitigated: challenge` detection (`PortalChallengeError` with zero retries on 403/429), `RateLimitError` on non-retried 429s, and the thread-safe two-tier in-memory circuit breaker (`_host_cooldown_until`, `_bucket_circuit_until`, `_bucket_failed_hosts`, `bypass_circuit: bool = False`) in `PoliteHttpClient`, plus offline `httpx.MockTransport` + fake-clock tests in `backend/tests/test_connectors.py` covering Tier 1 isolation, Tier 2 domain circuit tripping, cooldown expiry, and single-host probe recovery.

## 3. Workday Connector Hygiene & Serialized Detail Fetching

- [x] 3.1 Update `WorkdayConnector` in `backend/src/outwall/connectors/workday.py` to set `detail_fetch_max_workers = 1`, send `Origin`, `Referer`, and `Accept-Language` headers on list and detail requests, set `retry_429=False` across `check`, `list_jobs`, and `fetch_detail`, and forward `bypass_circuit` in `check()`; verify with offline unit tests in `backend/tests/test_connectors.py`.

## 4. Expedition Detail Cache Reuse, Placeholder Preservation & Single-Company Check Probe

- [x] 4.1 Update `run_expedition` in `backend/src/outwall/services/expedition.py` to preserve existing non-placeholder `job.locations_json` / `job.location_raw` against placeholder list rows, hydrate `NormalizedJob` from persisted `job.description_text` + resolved locations before `evaluate_pre_detail()`, honor `connector.detail_fetch_max_workers`, and abort remaining `need_detail` items for a company on `RateLimitError`, `PortalChallengeError`, or `CircuitOpenError`.
- [x] 4.2 Update `POST /api/v1/companies/check` in `backend/src/outwall/api/routes_companies.py` to pass `bypass_circuit=True` only when `company_ids` explicitly specifies exactly 1 company (`bypass_circuit=False` for bulk/all checks), and add offline integration tests in `backend/tests/test_api_integration.py` covering expedition detail reuse, placeholder preservation, mid-expedition Tier 1/Tier 2 circuit breaking, serialized detail abort, and single-vs-bulk company check probing.

## 5. Full Offline Verification & CI Alignment

- [x] 5.1 Run `make check` (`ruff check backend`, offline `pytest -v backend/tests`, `alembic upgrade head`, and `openapi-check` confirming zero drift in `docs/openapi.json`) and confirm all new test cases are executed by `.github/workflows/ci.yml` with zero live network calls.
