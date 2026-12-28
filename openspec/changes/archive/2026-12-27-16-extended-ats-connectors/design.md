# Design

## Context

See [proposal.md](proposal.md) for motivation and scope. Outwall currently registers 9 public ATS connectors and seeds 51 companies in `backend/seed/defaults.json`. `PoliteHttpClient` (`backend/src/outwall/connectors/http_client.py`) currently exposes JSON-only helpers (`get_json`, `post_json`, `request_json`) with per-host pacing, stateless cookie isolation, Cloudflare challenge fail-fast, `Retry-After` handling, and a two-tier Workday circuit breaker.

Two rounds of live read-only probes on 2026-12-25 established exact portal status across all candidate employers:

| Company | Platform / Route | Probe Result | Decision |
| --- | --- | --- | --- |
| Uber | `oracle_recruiting` (`iaziqy.fa.ocs.oraclecloud.com`, `CX_1`) | List `200` (933 jobs), detail `200` (1,406-char JSON desc), no Cloudflare | Add config-only seed entry |
| NetApp | `eightfold` (`netapp.eightfold.ai`, `netapp.com`) | PCSX `403` (`PCSX is not enabled for this user.`); legacy `/api/apply/v2/jobs` `200` (235 jobs), detail `200` (9,810-char desc) | Add `api_mode: "apply_v2"` to `eightfold` + seed entry |
| Todyl | `rippling` (`api.rippling.com`, slug `todyl-inc`) | v2 list `200` (18 rows -> 7 unique IDs), v1 detail `200` (`description.company`/`role`, `createdOn`, `workLocations`, `payRangeDetails`) | Add `rippling` connector + URL parser + seed entry |
| DriveNets | `comeet` (`comeet.co/careers-api/2.0`, uid `72.006`) | `400` without token; `200` JSON with public widget token (56 jobs, full `Description`/`Requirements`, single request) | Add `comeet` connector + seed entry (guided form only) |
| AppLogic Networks | `ukg_pro` (`recruiting2.ultipro.com`, `PRO1053PROC`, `d6eed263-4950-420d-b9f8-5b1a441c931e`) | `LoadSearchResults` POST `200` (11 jobs, ~700-char `BriefDescription`); `OpportunityDetail` `200` with `CandidateOpportunityDetail({...})` decodable via `json.JSONDecoder().raw_decode()` (5,605-char `Description` + compensation fields) | Add `ukg_pro` connector + URL parser + seed entry |
| Google | `google_careers` (`google.com/about/careers/applications/jobs/feed.xml`) | `200 text/xml`, gzip `3.13 MB` (`15.7 MB` uncompressed), `cache-control: public, max-age=1500`; not disallowed in `robots.txt` (only `/jobs/results` is disallowed) | Add streaming `google_careers` connector + URL parser + seed entry |
| AMD | `careers.amd.com/api/jobs` | Timed out on both Python HTTP/1.1 and `curl` HTTP/2 (10s) | Excluded (edge WAF drops automated clients) |
| GitHub | `github.careers/api/jobs` | `200 text/html`, not JSON; iCIMS API requires vendor creds | Excluded |
| Keysight | `jobs.keysight.com/api/jobs` | `403` with `cf-mitigated: challenge` | Excluded |
| Meta | GraphQL | `robots.txt` prohibits automated collection + rotating token | Excluded |
| Molex, Siemens | Avature | Public search is HTML-only | Excluded |

## Goals / Non-Goals

**Goals:**
- Support all 6 verified employers in one cohesive vertical slice with clean platform-family reuse where available (`eightfold` `apply_v2`, `rippling`, `comeet`, `ukg_pro`, `google_careers`, plus config-only `oracle_recruiting` for Uber).
- Keep all HTTP calls routed through `PoliteHttpClient` so pacing, stateless cookies, Cloudflare challenge fail-fast, and `Retry-After` rules stay uniform.
- Maintain strict offline fixture test coverage across all 13 connectors with zero live network calls in CI.
- Preserve Web and Apple client parity with zero database schema or OpenAPI breaking changes.

**Non-Goals:**
- TLS fingerprinting, browser impersonation, CAPTCHA solving, or Cloudflare/WAF bypasses.
- Silent fallback from Eightfold PCSX to `apply_v2` on HTTP 403.
- Automatic Comeet token scraping from HTML pages.
- Database schema changes, Alembic migrations, scoring/filtering changes, or tailoring changes.

## Data Boundary: Shared Ingestion vs. User-Scoped Tables

- **Shared Ingestion tables (unchanged schemas):**
  - `companies`: receives 6 additive default rows (`uber`, `netapp`, `todyl`, `drivenets`, `applogicnetworks`, `google`) via `seed_defaults`; existing rows are never overwritten.
  - `jobs`: stores normalized postings emitted by the new connectors using existing columns (`external_id`, `title`, `location_raw`, `locations_json`, `team`, `url`, `posted_date`, `posted_at`, `description_text`, `salary_raw`, `workplace_type`, `detail_fetched`).
  - `expeditions`: records run funnel counts and per-company errors in `stats_json.errors`.
- **User-Scoped tables (untouched, `user_id` FK scoped):**
  - `users`, `territories`, `dossiers`, `user_schedules`, `user_job_states`, `tailor_sessions`.

## Decisions

### 1. Extend `PoliteHttpClient` with `get_text` and `stream_bytes`
- **Decision:** Extract shared request execution, retry, challenge detection, `Retry-After`, and host-cooldown logic into an internal helper reused by `request_json`, a new `get_text(url, *, params=..., headers=..., retry_429=..., bypass_circuit=...) -> str`, and a new context manager `stream_bytes(url, *, params=..., headers=..., bypass_circuit=..., chunk_size=65536)` yielding `bytes` chunks via `httpx.Client.stream(...)`.
- **Why:** `ukg_pro` needs HTML text containing the embedded `CandidateOpportunityDetail({...})` JSON object, and `google_careers` needs bounded streaming over a ~15.7 MB uncompressed XML feed without buffering it entirely in memory (especially during `check`). Sharing `PoliteHttpClient` guarantees stateless cookies, pacing, and `PortalChallengeError` handling across all transports.
- **Alternative rejected:** Calling `httpx` directly inside connectors would bypass pacing, cookie isolation, and challenge fail-fast rules.

### 2. Eightfold legacy `api_mode` (`"pcsx"` default vs `"apply_v2"`)
- **Decision:** Add optional `api_mode` config key to `EightfoldConnector` accepting `"pcsx"` (default) or `"apply_v2"`. In `apply_v2` mode, list calls `GET https://{host}/api/apply/v2/jobs?domain={domain}&start={start}&num={num}` (using `query` and `location` when set, page size `10`), and detail calls `GET https://{host}/api/apply/v2/jobs/{id}?domain={domain}`. Reject unknown `api_mode` values with an actionable `ConnectorError`. Keep PCSX HTTP 403 error messaging unchanged with no silent fallback.
- **Why:** Reuses the existing `eightfold` connector family without adding a duplicate connector type to Web/Apple pickers, and keeps mode selection explicit so PCSX misconfigurations remain diagnosable.
- **Field mapping (`apply_v2`):**
  - `external_id` <- `str(row["id"])`
  - `title` <- `row["name"]`
  - `locations` <- `row["locations"]` (fallback `[row["location"]]`)
  - `team` <- `row["department"]`
  - `posted_date` / `posted_at` <- `row["t_create"]` (fallback `row["t_update"]`) via `parse_posted_at`
  - `workplace_type` <- `normalize_workplace_type(row.get("work_location_option"))`
  - `url` <- `row["canonicalPositionUrl"]` (fallback `https://{host}/careers/job/{id}`)
  - `description_text` <- `html_to_text(detail.get("job_description"))`

### 3. Rippling ATS connector (`rippling`)
- **Decision:** Implement `RipplingConnector` targeting `api.rippling.com`:
  - List: `GET https://api.rippling.com/platform/api/ats/v2/board/{slug}/jobs?page={page}&pageSize=100` (0-indexed; stop on empty `items` or `page + 1 >= totalPages`).
  - Deduplication: Todyl's live probe returned 18 rows for 7 unique job IDs. Merge repeated rows by `id`, combining unique location names from `locations[].name` (or formatted city/state/country), and compute `workplace_type` conservatively (only emit `"remote"` when every observed `workplaceType` is remote; do not promote mixed onsite/hybrid + remote roles to `"remote"`).
  - Detail: `GET https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs/{id}` joins non-empty `description["company"]` and `description["role"]` via `html_to_text`, parses `createdOn` via `parse_posted_at`, merges `workLocations`, and formats structured `payRangeDetails` (when non-empty) into `salary_raw`.
  - Error handling: HTTP 400/404 maps to an actionable `ConnectorError` naming the Rippling `slug`.
- **URL parser:** `https://ats.rippling.com/<slug>[/jobs[/<id>]]` maps deterministically to `rippling` with `{"slug": slug}`.

### 4. Comeet Careers API connector (`comeet`)
- **Decision:** Implement `ComeetConnector` calling `GET https://www.comeet.co/careers-api/2.0/company/{company_uid}/positions?token={token}&details=true` once per run.
  - Because `details=true` returns full `details[]` (`Description`, `Requirements`, etc.), set `detail_fetched = True` in `list_jobs` and treat `fetch_detail` as a no-op returning `job` (avoiding 56 redundant requests).
  - Map `uid` -> `external_id`, `name` -> `title`, `department` -> `team`, `location` (`name` or city/state/country) -> `locations`, `time_updated` -> `posted_date`/`posted_at`, `url_active_page` (falling back to `url_comeet_hosted_page` / `url_recruit_hosted_page`) -> `url`. Normalize `workplace_type` from top-level `workplace_type`, falling back to `"remote"` only when `location.is_remote` is truthy and no contradicting workplace type is present.
  - **Public widget token handling:** Comeet's careers API token is a public, read-only client identifier embedded in the employer's public Comeet board page, not a private secret or credential. Still, avoid printing the full raw `token` value in error messages (name `company_uid` and `token` as fields to verify, or show only a masked hint).
- **URL parser:** Not auto-parsed because Comeet board URLs omit the widget `token`; configured via the guided form.

### 5. UKG Pro Recruiting connector (`ukg_pro`)
- **Decision:** Implement `UkgProConnector` for `recruiting*.ultipro.{com,ca}` boards:
  - List: `POST https://{host}/{tenant}/JobBoard/{board_id}/JobBoardView/LoadSearchResults` with `{"opportunitySearch": {"Top": limit, "Skip": offset, "QueryString": search_text, "OrderBy": [], "Filters": []}, "matchCriteria": {}}`. Default `limit: 50`, `max_pages: 5`. Deduplicate by `Id`; map `Title`, `Locations[].LocalizedName`, `PostedDate`, `JobLocationType`, and initial `BriefDescription` via `html_to_text`.
  - Detail: `GET https://{host}/{tenant}/JobBoard/{board_id}/OpportunityDetail?opportunityId={id}` via `PoliteHttpClient.get_text`. Locate `CandidateOpportunityDetail(` and decode the following `{...}` JSON object using `json.JSONDecoder().raw_decode()`. No regex HTML parsing or DOM scraping.
  - Map `Description` (HTML -> text), refined `Locations`, `PostedDate`, `JobLocationType`, and salary fields (`PayRange`, or `CompensationAnnualMinimum`/`CompensationAnnualMaximum` with `CompensationCurrencyCode`/`CompensationCurrency`) into `salary_raw`.
  - **Fallback on missing detail marker:** if the response lacks a valid `CandidateOpportunityDetail` JSON object and the job already has a non-empty `BriefDescription`, keep it and mark `detail_fetched = True` (or raise `ConnectorError` naming the opportunity ID when no usable description exists).
- **URL parser:** `https://<host>/<tenant>/JobBoard/<board_id>` for `*.ultipro.com` and `*.ultipro.ca` hosts parses deterministically to `ukg_pro`.

### 6. Google Careers XML feed connector (`google_careers`)
- **Decision:** Implement `GoogleCareersConnector` streaming `https://www.google.com/about/careers/applications/jobs/feed.xml` (overridable via optional `feed_url`):
  - Wrap `http_client.stream_bytes` in an adapter implementing `read(size)` (with `Accept-Encoding: gzip`, letting `httpx` transparently decompress gzip streams) and feed it directly to `xml.etree.ElementTree.iterparse(stream, events=("end",))`.
  - On each `</job>` event, extract fields, apply case-insensitive substring filters for `employer` (optional) and `query` (optional, matching title, description, or categories), call `elem.clear()` immediately to keep memory bounded, deduplicate by `<jobid>`, and stop as soon as `max_jobs` (default `500`) matching rows are emitted.
  - Health `check` streams only until the first 5 `<job>` elements (or EOF) are parsed, then exits the `stream_bytes` context manager so the socket closes early without transferring all 15.7 MB uncompressed bytes.
  - Field mapping (verified against live `<job>` element on 2026-12-25):
    - `external_id` <- `<jobid>`
    - `title` <- `<title>`
    - `description_text` <- `html_to_text(<description>)` (`detail_fetched = True`; includes US salary text)
    - `url` <- `<url>`
    - `posted_date` / `posted_at` <- `<published>`
    - `team` <- `<employer>` + `<categories>/<category>` joined cleanly (e.g. `"DeepMind | PROGRAM_MANAGEMENT"`)
    - `locations` <- deduplicated `"city, state, country"` strings from `<locations>/<location>`
    - `workplace_type` <- `normalize_workplace_type(<remote>)`, falling back to `<isHybrid>` (`"Yes"` -> `"hybrid"`) then `<isRemote>` (`"Yes"` -> `"remote"`)
- **URL parser:** `careers.google.com` and `google.com/about/careers/...` (`www.google.com/about/careers/...`) parse deterministically to `id: "google"`, `name: "Google"`, `connector_type: "google_careers"`, `broad_portal: true`.

### 7. Default catalog seed entries (51 -> 56 companies, `palantir` removed)
- `uber`: `oracle_recruiting`, `{"host": "iaziqy.fa.ocs.oraclecloud.com", "site_number": "CX_1", "search_text": "", "limit": 100, "max_pages": 3}`, `broad_portal: true`, `enabled: true`
- `netapp`: `eightfold`, `{"host": "netapp.eightfold.ai", "domain": "netapp.com", "api_mode": "apply_v2", "search_text": "", "location": "", "max_pages": 10}`, `broad_portal: true`, `enabled: true`
- `todyl`: `rippling`, `{"slug": "todyl-inc"}`, `broad_portal: false`, `enabled: true`
- `drivenets`: `comeet`, `{"company_uid": "72.006", "token": "2769D81626762C4E762762C4EC4E1626"}`, `broad_portal: false`, `enabled: true`
- `applogicnetworks`: `ukg_pro`, `{"host": "recruiting2.ultipro.com", "tenant": "PRO1053PROC", "board_id": "d6eed263-4950-420d-b9f8-5b1a441c931e", "search_text": "", "limit": 50, "max_pages": 5}`, `broad_portal: false`, `enabled: true`
- `google`: `google_careers`, `{"query": "", "employer": "", "max_jobs": 500}`, `broad_portal: true`, `enabled: true`

### 8. Web and Apple Client Parity
- **Web:** extend `ConnectorType`, `CONNECTOR_OPTIONS`, `getDefaultConnectorConfig`, `validateCompanyDraft`, and `CompanyFormModal.tsx` with the 4 new connector types plus optional `api_mode` (`pcsx` / `apply_v2`) select on `eightfold`.
- **Apple:** add `"rippling"`, `"comeet"`, `"ukg_pro"`, and `"google_careers"` to `connectorTypes` in `ExpeditionsView.swift`. No OpenAPI schema changes or client regeneration needed.

## Failure Modes & Idempotency Guarantees

- **Per-company fault isolation:** Every connector raises `ConnectorError` (or `PortalChallengeError` / `RateLimitError` / `CircuitOpenError`) on HTTP, parse, or config failures; expeditions record errors under `stats_json.errors[company_id]` and continue processing remaining companies.
- **Malformed XML / oversized Google feed:** `ET.iterparse` catches `ET.ParseError` and raises `ConnectorError`; `elem.clear()` keeps heap usage flat; `max_jobs` bounds output volume; `check` closes the stream after 5 sample jobs.
- **UKG Pro detail format drift:** If `CandidateOpportunityDetail(` is missing or `raw_decode` raises `json.JSONDecodeError`, fall back to sanitized `BriefDescription` when available, otherwise raise `ConnectorError` for that job without crashing the expedition.
- **Comeet token rotation:** If DriveNets rotates its public widget token, Comeet returns 401/403/400; error message names `company_uid` and `token` (without echoing the full raw token) so the user can update it via the Edit Company modal.
- **Rippling duplicate IDs & detail calls:** List rows are deduplicated by `id` with merged locations before detail enrichment; re-runs stay idempotent on `(company_id, external_id)`.
- **Additive seed idempotency:** `seed_defaults` inserts only missing company IDs; local edits, disabled toggles, or rotated tokens saved by the user are never overwritten.

## Risks / Trade-offs

- [Google `feed.xml` is 15.7 MB uncompressed with ToS caveats for automated reuse] -> Default to polite single fetch with `max-age=1500` awareness, streaming `iterparse`, `max_jobs: 500`, and early stream close on `check`; users can disable Google anytime in the Companies UI.
- [Comeet token is embedded in public HTML and can rotate] -> Keep token editable in `CompanyFormModal` and omit automatic HTML scraping; surface masked actionable error on auth failure.
- [UKG Pro `OpportunityDetail` is an HTML wrapper around JS] -> Parse exclusively via `json.JSONDecoder().raw_decode()` on the `CandidateOpportunityDetail(` argument with `BriefDescription` fallback; zero DOM scraping.
- [Rippling / Comeet / Google / UKG Pro APIs are undocumented public endpoints] -> Lock parsing invariants with offline fixtures and keep per-company fault isolation enabled.
- [Seed count tests hard-code 51] -> Update expected count to 56 (6 added, `palantir` removed) and add per-entry assertions in `test_schema_and_seed.py` and `test_api_integration.py`.

## Migration Plan

1. No database schema migration required.
2. Fresh installs seed all 56 default companies (`palantir` is no longer seeded); existing installs gain the 6 new missing IDs on next startup `seed_defaults` run without touching existing rows.
3. Rollback: revert code and seed changes; already-seeded company rows can be disabled or removed via the Companies UI.
