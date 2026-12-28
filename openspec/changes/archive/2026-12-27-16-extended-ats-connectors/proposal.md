# Proposal

## Why

Outwall currently registers 9 public ATS connectors, leaving 6 verified target employers uncovered: Uber (`oracle_recruiting`, accessible without Cloudflare), NetApp (Eightfold legacy `/api/apply/v2/jobs`, because PCSX returns HTTP 403), Todyl (Rippling ATS public JSON), DriveNets (Comeet public Careers API v2.0 JSON), AppLogic Networks (UKG Pro Recruiting JSON search + embedded JSON detail), and Google (public gzipped `feed.xml` with full descriptions and compensation ranges). Live read-only endpoint probes on 2026-12-25 confirmed all 6 are accessible without bypassing anti-bot gates, while AMD, GitHub, Keysight, Meta, Molex, and Siemens remain blocked.

## What Changes

**In Scope:**
- **Config-only seed entry (Uber):** add Uber to `backend/seed/defaults.json` on the existing `oracle_recruiting` connector (`host: "iaziqy.fa.ocs.oraclecloud.com"`, `site_number: "CX_1"`, `broad_portal: true`), avoiding the Cloudflare-protected `jobs.uber.com` route.
- **Eightfold legacy apply API mode (`eightfold` + NetApp):** add optional `api_mode` (`"pcsx"` default, `"apply_v2"` for legacy tenants) to `backend/src/outwall/connectors/eightfold.py` calling `/api/apply/v2/jobs` and `/api/apply/v2/jobs/{id}` while keeping PCSX default behavior and HTTP 403 diagnostics intact. Seed NetApp (`host: "netapp.eightfold.ai"`, `domain: "netapp.com"`, `api_mode: "apply_v2"`, `broad_portal: true`).
- **Polite non-JSON and streaming HTTP support:** extend `backend/src/outwall/connectors/http_client.py` with `get_text` and a streaming byte reader (`stream_bytes`) that share per-host pacing, stateless cookie isolation, Cloudflare challenge fail-fast, `Retry-After` handling, and `ConnectorError(status_code=...)`.
- **Rippling ATS connector (`rippling` + Todyl):** add `backend/src/outwall/connectors/rippling.py` using `GET https://api.rippling.com/platform/api/ats/v2/board/{slug}/jobs` (0-indexed pagination, deduplicating repeated multi-location rows by `id`) and `GET https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs/{id}` (joining `description.company` and `description.role`, `createdOn`, `workLocations`, and `payRangeDetails`). Add deterministic `ats.rippling.com/<slug>` URL auto-fill. Seed Todyl (`slug: "todyl-inc"`, `broad_portal: false`).
- **Comeet Careers API connector (`comeet` + DriveNets):** add `backend/src/outwall/connectors/comeet.py` using `GET https://www.comeet.co/careers-api/2.0/company/{company_uid}/positions?token={token}&details=true` (single-request full details, `detail_fetched = True`, joining `details[]` sections, `location` + `workplace_type`/`is_remote`, `time_updated`, and `url_active_page`). Guided form entry only (Comeet board URLs do not contain the public widget token). Seed DriveNets (`company_uid: "72.006"`, `token: "2769D81626762C4E762762C4EC4E1626"`, `broad_portal: false`).
- **UKG Pro Recruiting connector (`ukg_pro` + AppLogic Networks):** add `backend/src/outwall/connectors/ukg_pro.py` using `POST https://{host}/{tenant}/JobBoard/{board_id}/JobBoardView/LoadSearchResults` (offset pagination via `Top`/`Skip`) and `fetch_detail` via `PoliteHttpClient.get_text` on `OpportunityDetail?opportunityId={id}`, extracting the embedded JSON object from `CandidateOpportunityDetail({...})` via `json.JSONDecoder().raw_decode()` (no fragile DOM/regex scraping; full `Description`, compensation/pay range, refined `Locations`, `PostedDate`, and `JobLocationType`). Add deterministic `recruiting*.ultipro.*/<tenant>/JobBoard/<board_id>` URL auto-fill. Seed AppLogic Networks (`host: "recruiting2.ultipro.com"`, `tenant: "PRO1053PROC"`, `board_id: "d6eed263-4950-420d-b9f8-5b1a441c931e"`, `broad_portal: false`).
- **Google Careers XML feed connector (`google_careers` + Google):** add `backend/src/outwall/connectors/google_careers.py` streaming `https://www.google.com/about/careers/applications/jobs/feed.xml` (gzipped ~3.1 MB / 15.7 MB uncompressed, `cache-control: public, max-age=1500`, not disallowed in `robots.txt`) via `xml.etree.ElementTree.iterparse` with element clearing and configurable `query`, `employer`, `max_jobs` (default `500`), and optional `feed_url`. Maps `<jobid>`, `<title>`, `<description>` (full JD + salary ranges, `detail_fetched = True`), `<url>`, `<published>`, `<employer>` + `<categories>/<category>`, `<locations>/<location>`, and `<remote>`/`<isRemote>`/`<isHybrid>`. Health `check` streams only enough XML to confirm a valid `<jobs>` feed and sample rows. Add deterministic URL auto-fill for `careers.google.com` and `google.com/about/careers`. Seed Google (`query: ""`, `max_jobs: 500`, `broad_portal: true`).
- **Web and Apple client parity:** extend `web/src/features/companies/connectorSchemas.ts`, `CompanyFormModal.tsx`, and `CompanyManagement.test.tsx` to all 13 connector types (plus optional `api_mode` on `eightfold`); add `rippling`, `comeet`, `ukg_pro`, and `google_careers` to `connectorTypes` in `apple/Packages/OutwallKit/Sources/OutwallUI/Views/ExpeditionsView.swift`.
- **Offline fixture tests & CI wiring:** add local JSON, HTML, and XML fixtures for all 4 new connectors and Eightfold `apply_v2`, with zero live network calls in CI, verified via `make check`, `make web-check`, and `make apple-check`.

**Out of Scope:**
- **AMD:** `careers.amd.com/api/jobs` timed out on both Python HTTP/1.1 and `curl` HTTP/2 (edge WAF drops automated clients; no TLS fingerprinting or WAF bypass).
- **GitHub:** `github.careers/api/jobs` returns HTML; iCIMS API requires vendor credentials.
- **Keysight:** `jobs.keysight.com/api/jobs` returns HTTP 403 with `cf-mitigated: challenge`.
- **Meta:** `robots.txt` prohibits automated collection and GraphQL requires a rotating token.
- **Molex and Siemens:** Avature public search is HTML-only with no open public JSON feed.
- Database schema changes, Alembic migrations, breaking OpenAPI changes, and changes to scoring, filtering, salary rules, or resume tailoring.

## Capabilities

### New Capabilities
<!-- None: all additions extend existing ingestion, API, and web capabilities. -->

### Modified Capabilities
- `ats-ingestion`: extend the connector registry and offline fixture coverage from 9 to 13 types; add polite non-JSON/streaming HTTP support; add Eightfold `apply_v2` legacy mode; add `rippling`, `comeet`, `ukg_pro`, and `google_careers` ingestion requirements.
- `expedition-api`: extend deterministic career URL auto-fill for Rippling, UKG Pro, and Google Careers URLs; extend additive default company seeding with verified entries for Uber, NetApp, Todyl, DriveNets, AppLogic Networks, and Google.
- `scout-hq-web-app`: extend the guided add/edit company modal from 9 to 13 connector types with typed fields and validation for `rippling`, `comeet`, `ukg_pro`, and `google_careers`, plus optional `api_mode` on `eightfold`.

## Impact

- **Backend:** updates to `connectors/http_client.py`, `connectors/eightfold.py`, `connectors/__init__.py`, `services/company_url_parser.py`, and `seed/defaults.json`; new `connectors/rippling.py`, `connectors/comeet.py`, `connectors/ukg_pro.py`, and `connectors/google_careers.py`; new offline fixtures and tests across `backend/tests/`.
- **Web:** `web/src/features/companies/connectorSchemas.ts`, `web/src/features/companies/CompanyFormModal.tsx`, and `web/src/features/companies/CompanyManagement.test.tsx`.
- **Apple:** `apple/Packages/OutwallKit/Sources/OutwallUI/Views/ExpeditionsView.swift` connector picker adds the 4 new identifiers; generated Swift API client types are unchanged.
- **API and database:** no schema changes, no Alembic migrations, and no breaking OpenAPI changes. `connector_type` remains a validated string and `connector_config_json` holds per-connector settings.
