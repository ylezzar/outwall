# Proposal

## Why

Outwall supports only 7 ATS platforms, and the Workday URL parser rejects real portal shapes: tenants with underscores served on hyphenated host labels, and `wdN.myworkdaysite.com/recruiting/<tenant>/<site>` sites. Adding one connector per company does not scale. Many target companies run on two shared platform families, Oracle Recruiting Cloud and Eightfold, so one data-only company entry per company can cover them without new code.

## What Changes

**In Scope:**
- **Oracle Recruiting Cloud connector (`oracle_recruiting`):** list jobs from the public `recruitingCEJobRequisitions` resource and fetch details from `recruitingCEJobRequisitionDetails`, configured by `host` and `site_number`.
- **Eightfold connector (`eightfold`):** list jobs from the public `/api/pcsx/search` endpoint and fetch details from `/api/pcsx/position_details`, configured by `host` and `domain`.
- **Workday parser and config fixes:** map hyphenated host labels to underscore tenant IDs, parse `wdN.myworkdaysite.com/recruiting/<tenant>/<site>` URLs, add an optional `host` config override, and return clear diagnostics for HTTP 422/404 tenant or site mistakes.
- **Career URL auto-fill:** parse Oracle Recruiting Cloud URLs on `*.oraclecloud.com` with a `/sites/<site_number>` path, plus the Workday shapes above. Eightfold and custom-domain Oracle hosts need guided form entry because they cannot be derived from a URL.
- **Web company form:** add connector options, defaults, validation, and guided fields for `oracle_recruiting` and `eightfold`; add optional Workday `host`.
- **Apple company picker:** add the two new connector type identifiers to the Apple add-company picker.
- **Seed catalog:** add verified target companies that run on supported families and correct their portal configs.
- **Offline verification:** fixtures and tests for all 9 connectors, URL parsing, seed data, and the web form.

**Out of Scope:**
- A generic `json_api` connector for AMD or Snap custom feeds, HTML scraping, or any bot-gate bypass.
- Single-company platforms (UKG Pro, Comeet, Rippling, iCIMS, Avature), Cloudflare-gated sites, and Google or Meta.
- Eightfold legacy `/api/apply/v2/jobs` fallback when PCSX is not enabled.
- Schema migrations, database changes, OpenAPI breaking changes, or changes to scoring and resume tailoring.

## Capabilities

### New Capabilities
<!-- None: all behavior extends existing ingestion, API, and web capabilities. -->

### Modified Capabilities
- `ats-ingestion`: extend the connector registry and fixture coverage to 9 types; add Oracle Recruiting Cloud and Eightfold ingestion requirements; add Workday tenant/host compatibility and actionable configuration error requirements.
- `expedition-api`: extend deterministic career URL parsing for Workday underscore/`myworkdaysite.com` URLs and Oracle Recruiting Cloud URLs.
- `scout-hq-web-app`: extend the guided company modal from 7 to 9 connector types with typed fields for the new connectors and optional Workday `host`.

## Impact

- **Backend:** new `connectors/oracle_recruiting.py` and `connectors/eightfold.py`; updates to `connectors/__init__.py`, `connectors/base.py`, `connectors/http_client.py`, `connectors/workday.py`, `services/company_url_parser.py`, `seed/defaults.json`, and offline tests with fixtures.
- **Web:** `features/companies/connectorSchemas.ts`, `features/companies/CompanyFormModal.tsx`, and company management tests.
- **Apple:** `ExpeditionsView.swift` connector picker adds the two connector type identifiers; generated Swift client types are unchanged.
- **API and database:** no schema changes, no migrations, and no breaking API changes. `connector_type` remains a validated string and `connector_config_json` holds per-family settings.
