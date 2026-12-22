# Design

## Context

See [proposal.md](proposal.md) for motivation. Outwall currently registers 7 connectors (`apple`, `amazon`, `workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`). Company entries are data rows (`companies.connector_type` + `companies.connector_config_json`) in the shared ingestion catalog, and `get_connector()` builds the connector from that config. The web company form keeps a parallel typed list in `web/src/features/companies/connectorSchemas.ts`.

Two platform families cover many target companies with one connector each: Oracle Recruiting Cloud (public HCM REST resources on tenant `*.oraclecloud.com` hosts or custom domains) and Eightfold (public PCSX JSON search and detail endpoints on `*.eightfold.ai` or custom career hosts). The Workday connector works, but the URL parser rejects real portal shapes: tenant IDs with underscores (hostnames use hyphens instead) and `wdN.myworkdaysite.com/recruiting/<tenant>/<site>` sites.

## Goals / Non-Goals

**Goals:**
- Add companies on Oracle Recruiting Cloud and Eightfold with data-only catalog entries and zero per-company code.
- Make all Workday portal shapes in the catalog parse and run without manual hacks, and make wrong Workday tenant/site values produce actionable errors.
- Keep the shared `PoliteHttpClient` behavior: per-host pacing, stateless cookies, fail-fast 4xx, no bot-gate bypass.
- Keep all new parsing verified by offline fixtures.

**Non-Goals:**
- A generic JSON connector for custom feeds (AMD, Snap) or any HTML scraping.
- Eightfold legacy `/api/apply/v2/jobs` support for PCSX-disabled tenants.
- Persisting new connector state, migrations, or changing OpenAPI schemas (`connector_type` stays a validated string).
- Changing `expedition.py` ingestion behavior; new connectors plug into the existing flow.

## Decisions

### 1. Platform-family connectors with a data-only company catalog
- **Decision:** Add `oracle_recruiting` and `eightfold` connector classes to `CONNECTOR_REGISTRY`; every company-specific value (`host`, `site_number`, `domain`, search text, paging) stays in `companies.connector_config_json`.
- **Why:** Adding a company becomes a catalog row plus optional UI entry, not a code change. Both platforms share one API shape across tenants.
- **Alternative rejected:** Per-company connectors or a config-driven generic HTTP connector. Per-company code has high maintenance; a generic connector cannot normalize platform-specific payloads or give clear config validation.

### 2. Oracle Recruiting Cloud connector (`connectors/oracle_recruiting.py`)
- **Config:** `host` (required; hostname only, optional `https://` and trailing `/` stripped), `site_number` (required, e.g. `CX_1`), `search_text` (default `""`), `limit` (default `100`, clamped `1..100`), `max_pages` (default `5`).
- **List request:** `GET https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions` with query parameters:
  - `onlyData=true`
  - `expand=requisitionList.secondaryLocations`
  - `finder=findReqs;siteNumber={site_number},limit={limit},offset={offset},sortBy=POSTING_DATES_DESC` (append `,keyword="{escaped_search_text}"` when `search_text` is non-empty).
- **List parsing:** read `items[0].TotalJobsCount` and `items[0].requisitionList[]`. Skip rows without `Id`. Emit `external_id = str(Id)`, `title` from `Title`, `location_raw`/`locations` from `PrimaryLocation` plus secondary location entries (deduplicated, non-empty), `posted_date` from `PostedDate` (raw preserved) and `posted_at` via `parse_posted_at`, `workplace_type` via `normalize_workplace_type(WorkplaceType)` (handles `Remote`, `Hybrid`, `On-site`), `url = https://{host}/hcmUI/CandidateExperience/en/sites/{site_number}/job/{Id}`, and `raw_metadata={"requisition_id": str(Id)}`. Stop paging when the page is empty, there are no new IDs, or `offset + len(page) >= TotalJobsCount`.
- **Detail request:** `GET https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails` with `expand=all`, `onlyData=true`, and `finder=ById;Id="{Id}",siteNumber={site_number}`. Read `items[0]`.
- **Detail parsing:** concatenate non-empty `ExternalDescriptionStr`, `ExternalQualificationsStr`, and `ExternalResponsibilitiesStr` with blank lines and pass through `html_to_text`; update `locations`/`location_raw` from primary and secondary/other location fields when present; refine `workplace_type` when structured value present; use `ExternalURL` if present, else keep the canonical site URL; set `detail_fetched = True`. Never set `salary_raw` unless the source provides a structured value; salary extraction remains in filtering, and unlisted stays `unlisted`.
- **Compliance:** only public GET requests through `PoliteHttpClient`; no cookies, no HTML scraping, no retries on non-429 4xx. `check()` requests the first page with `limit=5` and reports sample count and total.
- **Errors:** map HTTP 400/403/404/422 into `ConnectorError` messages that name the request and the configured `host`/`site_number` so the user can fix the catalog entry.

### 3. Eightfold PCSX connector (`connectors/eightfold.py`)
- **Config:** `host` (required; hostname only, normalized like Oracle), `domain` (required; the employer's registered domain, e.g. `microsoft.com`), `search_text` (default `""`), `location` (default `""`), `max_pages` (default `5`). Page size is fixed at 10 by the platform; expose `PAGE_SIZE = 10` as a class constant.
- **List request:** `GET https://{host}/api/pcsx/search` with `domain`, `query` (`search_text`), `location`, `sort_by=timestamp`, and `start` (`page_idx * 10`). Stop when a page has no positions, `start` reaches `data.count`, or rows are all duplicates.
- **List parsing:** read `data.count` and `data.positions[]`. Emit `external_id = str(id)`, `title` from `name`, `locations` from `locations` (fall back to `standardizedLocations` when empty), `location_raw` joined with `" | "`, `team` from `department`, `posted_date` as the raw epoch string and `posted_at` via `parse_posted_at(str(postedTs))` (epoch seconds), `workplace_type = normalize_workplace_type(workLocationOption)`, `url = urljoin("https://{host}/", positionUrl)` when `positionUrl` is present, else `https://{host}/careers/job/{id}`, and `raw_metadata={"position_id": str(id)}`.
- **Detail request:** `GET https://{host}/api/pcsx/position_details` with `position_id`, `domain`, `hl=en`. Accept a `position` object or a top-level payload.
- **Detail parsing:** build `description_text` from non-empty description/qualification/responsibility fields (e.g. `jobDescription`, `jobQualifications`, `jobResponsibilities`) via `html_to_text`; refine `locations` from detail location fields when present; refine `workplace_type` from `workLocationOption`; update `url` from an absolute detail apply URL when present; keep list values when detail fields are absent; set `detail_fetched = True`.
- **403 diagnostics:** when the search endpoint returns HTTP 403, raise `ConnectorError` stating that Eightfold PCSX search is unavailable or not enabled for `host`/`domain`, and that the domain may not match the career site. Do not fall back to scraping or `/api/apply/v2/jobs`.
- **Compliance:** same as Oracle: public GETs through `PoliteHttpClient`, per-host pacing, no challenge bypass.

### 4. Workday tenant, host, and error compatibility (`company_url_parser.py`, `workday.py`)
- **Tenant mapping:** Workday tenant IDs can contain underscores (`vhr_genband`, `osv_a10networks`) while DNS host labels use hyphens (`vhr-genband.wd1.myworkdayjobs.com`). Treat config `tenant` as the CXS tenant ID. `_base_host()` derives the host label by replacing `_` with `-`: `https://{tenant.replace("_", "-")}.{wd_instance}.myworkdayjobs.com`. Existing configs without underscores are unchanged.
- **Parser `myworkdayjobs.com`:** keep host regex for `^(?P<host_label>[a-z0-9-]+)\.(?P<wd_instance>wd\d+)\.myworkdayjobs\.com$`; set `tenant = host_label.replace("-", "_")` because Workday tenant IDs do not contain hyphens in the CXS path.
- **Parser `myworkdaysite.com`:** add regex for `^(?P<wd_instance>wd\d+)\.myworkdaysite\.com$`; path shape `[<locale>/]recruiting/<tenant>/<site>[/...]` (site may contain further subpaths). Set `tenant` from path, `site` from path, `wd_instance`, and add `host: "{wd_instance}.myworkdaysite.com"`. Keep `id`, `name` derived from tenant via existing slug/name helpers.
- **Connector host override:** if config `host` is non-empty, use `https://{host}` as base host; otherwise derive from tenant/wd_instance. Public site base: for `myworkdaysite.com` hosts use `{base}/en-US/recruiting/{tenant}/{site}`; otherwise keep `{base}/en-US/{site}`. Use the public site base for `Referer` and generated job URLs, and the CXS base for list/detail paths.
- **Workday shared bucket:** include `*.myworkdaysite.com` next to `*.myworkdayjobs.com` in `PoliteHttpClient._rate_limit_bucket()` so pacing and the two-tier circuit/cooldown apply to both Workday domains.
- **Actionable HTTP errors:** add optional `status_code: int | None = None` to `ConnectorError` and set it in `PoliteHttpClient.request_json()` when raising on HTTP 4xx/5xx/429. In `WorkdayConnector`, catch `ConnectorError` with `status_code in {404, 422}` around list and detail requests and re-raise with a message containing the HTTP status and the configured `tenant`, `wd_instance`, and `site`, prompting the user to verify them against the career site URL. `check()` returns `ok: False` with that message; expeditions already isolate the error per company via `stats_json.errors`.
- **Why `host` in config:** `myworkdaysite.com` puts instance in the host and tenant/site in the path; a single derived host template cannot cover both domains. Keeping `host` optional avoids changing existing configs and OpenAPI contracts.

### 5. Career URL auto-fill (`services/company_url_parser.py`, `config.yaml` guardrail wording)
- **Oracle:** recognize hosts matching `*.oraclecloud.com`. Find the path segment `sites` and take the next segment as `site_number` (preserve case, e.g. `CX_1`); if absent, raise `ValueError` naming the required `/sites/<site_number>` path. Return `connector_type: "oracle_recruiting"`, `connector_config_json: {host, site_number, search_text: "", limit: 100, max_pages: 5}`, `id` from the first host label with leading `fa-` trimmed when usable, `@` name humanized from that label, `broad_portal: false`.
- **Workday:** outputs above; `connector_config_json` gains `host` only for `myworkdaysite.com` URLs.
- **Eightfold:** not auto-detected. Hosts such as `apply.careers.microsoft.com` or `careers.qualcomm.com`, and custom-domain Oracle hosts, have no shared URL suffix that identifies the platform or its `domain`. Users select `eightfold` (or `oracle_recruiting`) in the guided form and enter `host` and `domain`/`site_number`; this is documented in the form placeholders and parser guidance text.
- Update `_SUPPORTED_EXAMPLES` to list Oracle Recruiting Cloud and both Workday URL shapes.

### 6. Web company form (`connectorSchemas.ts`, `CompanyFormModal.tsx`)
- Extend `ConnectorType` with `"oracle_recruiting"` and `"eightfold"`; add options labeled `Oracle Recruiting Cloud` and `Eightfold`.
- Defaults: `oracle_recruiting` → `{host: "", site_number: "", search_text: "", limit: 100, max_pages: 5}`; `eightfold` → `{host: "", domain: "", search_text: "", location: "", max_pages: 5}`. Hydration preserves existing keys.
- Validation: require `host` and `site_number` for Oracle, `host` and `domain` for Eightfold, keep `tenant`+`site` required and `host` optional for Workday.
- Guided fields: add inputs for the new config keys and the optional Workday `host`; keep the existing `Advanced JSON` merge behavior so extra keys survive.
- Tests: extend `CompanyManagement.test.tsx` (Vitest) and any affected web checks; ensure `make web-check` passes.
- **Apple parity:** add `oracle_recruiting` and `eightfold` to the `connectorTypes` array in `apple/Packages/OutwallKit/Sources/OutwallUI/Views/ExpeditionsView.swift`. The generated Swift API client is unchanged because OpenAPI schemas do not change; `make apple-check` verifies drift and build.

### 7. Seed catalog refresh (`backend/seed/defaults.json`)
- Add verified companies on supported families: Ditto (Ashby `Ditto`), Sunday Robotics (Ashby `sunday`), Alarm.com (Greenhouse `alarmcom`), Telesat (Lever `telesat`), Snap (Workday `snapchat`, `wd1`, site `snap`), Palo Alto Networks (Workday `paloaltonetworks`, `wd5`, site `panwexternalcareers`), Akamai and Infoblox and Nokia and Fortinet (Oracle Recruiting Cloud configs from exploration), Microsoft and Qualcomm (Eightfold configs from exploration).
- Confirm each host/domain/site against the public portal before adding; omit companies whose exact config is still unverified (e.g. Ericsson, NetApp, Oracle OCI).
- `seed_defaults` only inserts companies when the `companies` table is empty; existing local catalogs get the same entries through the Add Company modal or `POST /api/v1/companies`. No migration or upsert change.

### 8. Tests and fixtures
- New fixtures: `oracle_recruiting_list.json`, `oracle_recruiting_detail.json`, `eightfold_search.json`, `eightfold_detail.json`.
- `test_connectors.py`: update registry test to 9 sorted types; replace the old `"eightfold"` unknown-type example with a truly unknown type; add Oracle list/detail/pagination/error tests, Eightfold search/detail/403 tests, Workday underscore-tenant and `myworkdaysite.com` host tests, and Workday 422 actionable-error tests.
- `test_company_url_parser.py`: add Oracle URL parse and missing-`/sites/` rejection, Workday hyphen→underscore mapping, `myworkdaysite.com` parse with and without locale, and keep existing cases passing.
- `test_schema_and_seed.py`: update expected company count and connector-type set after seed additions.
- All tests are collected by existing `make check` / `make web-check` and `.github/workflows/ci.yml`; zero live network calls.

## Failure Modes & Idempotency Guarantees

- **Shared vs user-scoped tables:** This change touches only shared ingestion records (`companies`, `jobs`, `expeditions` stats). User-scoped tables (`user_job_states`, `territories`, `dossiers`, `tailor_sessions`, `user_schedules`) have no schema or behavioral change. No Alembic migration is needed.
- **Idempotency:** Jobs deduplicate on `(company_id, external_id)` using ORC `Id` and Eightfold `id` (string form). Re-ingestion updates metadata and preserves `saved`, `applied`, `dismissed`, and `scored` triage states. Detail reuse in `run_expedition` applies automatically when description and resolved locations are already stored.
- **Fault isolation:** A bad Oracle/Eightfold config (400/403/404/422) raises `ConnectorError`; `run_expedition` records `stats_json.errors[company_id]` and continues other companies. A PCSX-disabled Eightfold tenant gets an actionable 403 message.
- **Rate limits and compliance:** All requests go through `PoliteHttpClient` with per-host pacing and stateless cookies. Workday continues fail-fast 429/challenge handling and the shared two-tier circuit; both Workday domains share one bucket. New connectors never scrape HTML or bypass challenges.
- **Detail failure isolation:** Existing expedition behavior records detail errors per `company_id:external_id` and keeps already-fetched jobs; unchanged.

## Risks / Trade-offs

- [Public but undocumented JSON endpoints may change] → Fixtures lock parsing; live `check()` and per-company expedition errors surface breakage quickly; fixes stay inside one family connector.
- [Eightfold `domain` must match the tenant; wrong value returns 403] → Actionable 403 message; guided form requires `host` and `domain`; config is editable.
- [Some Eightfold tenants disable PCSX and only expose legacy APIs] → Out of scope; explicit error, no silent scraping; can be added as a separate connector change later.
- [Hyphen-to-underscore tenant mapping is based on observed Workday behavior] → Verified in URL parser tests; configs remain editable (`tenant` plus optional `host`), and 422 diagnostics explain what to check.
- [Oracle custom-domain hosts cannot be auto-detected] → Guided form entry; parser covers `*.oraclecloud.com`; no guessing.
- [Seed additions could encode an unverified host/site] → Verify each portal before merging; omit unverified companies; seed changes affect only fresh databases.

## Migration Plan

1. Deploy backend and web together; no database migration or data backfill.
2. Existing companies keep their configs; Workday entries with underscore tenants or `myworkdaysite.com` URLs now parse/run, or can be switched to a `host` config via the Edit modal.
3. Existing installs add new-family companies via Add Company or `POST /api/v1/companies`; fresh installs get the verified seed entries.
4. Rollback: revert the code change. Newly added company rows and ingested jobs remain valid data; no schema rollback is needed.
