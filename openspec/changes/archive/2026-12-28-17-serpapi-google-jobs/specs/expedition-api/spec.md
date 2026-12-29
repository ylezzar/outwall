# Spec Delta

## Purpose

Add opt-in disabled `serpapi_google_jobs` default catalog entries for AMD, Meta, GitHub, Keysight, Molex, and Siemens while enforcing `.env`-only secret hygiene at the company management API boundary.

## MODIFIED Requirements

### Requirement: Additive Default Company Seeding
Startup seeding SHALL add default catalog companies whose IDs are missing from `companies` without modifying, re-enabling, or deleting existing company rows, and the default catalog SHALL include verified direct-portal entries plus opt-in disabled entries for compliant API-backed connectors requiring a user-supplied `.env` key.

#### Scenario: Existing catalog gains missing defaults without overwriting edits
- **WHEN** `seed_defaults` runs against a database whose `companies` table contains edited defaults, a removed default company, and a custom company
- **THEN** the missing default company MUST be inserted with its defaults, while edited default rows and custom rows MUST keep their existing name, connector config, enabled state, and other fields

#### Scenario: Verified config-only companies are seeded on supported connectors
- **WHEN** `seed_defaults` runs against an empty companies table with the default seed file
- **THEN** the catalog MUST include verified entries for Ericsson on `eightfold` (with `host` and `domain`), Oracle on `oracle_recruiting` (with `host` and `site_number`), Ford on `oracle_recruiting` (with the verified Oracle host behind `apply.ford.com` and `site_number: "CX_1"`), Ribbon Communications on `workday` (`tenant: "vhr_genband"`, `wd_instance: "wd1"`, `site: "ribboncareers"`), and A10 Networks on `workday` (`tenant: "osv_a10networks"`, `wd_instance: "wd503"`, `site: "A10CareerSite"`), and each entry MUST use only existing connector types with `enabled: true` and complete config values

#### Scenario: Verified extended connector companies are seeded with live-checked configs
- **WHEN** `seed_defaults` runs against an empty companies table with the default seed file
- **THEN** the catalog MUST also include enabled entries for Uber (`id: "uber"`, `oracle_recruiting`, `host: "iaziqy.fa.ocs.oraclecloud.com"`, `site_number: "CX_1"`, `broad_portal: true`), NetApp (`id: "netapp"`, `eightfold`, `host: "netapp.eightfold.ai"`, `domain: "netapp.com"`, `api_mode: "apply_v2"`, `broad_portal: true`), Todyl (`id: "todyl"`, `rippling`, `slug: "todyl-inc"`, `broad_portal: false`), DriveNets (`id: "drivenets"`, `comeet`, `company_uid: "72.006"`, non-empty public `token`, `broad_portal: false`), AppLogic Networks (`id: "applogicnetworks"`, `ukg_pro`, `host: "recruiting2.ultipro.com"`, `tenant: "PRO1053PROC"`, `board_id: "d6eed263-4950-420d-b9f8-5b1a441c931e"`, `broad_portal: false`), and Google (`id: "google"`, `google_careers`, `max_jobs: 500`, `broad_portal: true`), and MUST omit `palantir` from defaults

#### Scenario: Opt-in SerpApi Google Jobs companies are seeded disabled by default
- **WHEN** `seed_defaults` runs against an empty companies table with the default seed file
- **THEN** the catalog MUST include `amd`, `meta`, `github`, `keysight`, `molex`, and `siemens` on `serpapi_google_jobs`, each with `enabled: false`, `broad_portal: true`, `max_pages: 1`, `min_refresh_hours: 24`, non-empty `query` and `company_match`, `location: "United States"`, `gl: "us"`, `hl: "en"`, `chips: "date_posted:week"`, and NO `api_key` field in `connector_config_json`, totaling `62` seeded default companies (`56` enabled and `6` disabled)

#### Scenario: Only portal-verified entries enter the default catalog
- **WHEN** a candidate company's direct public ATS portal is blocked, challenged, disallowed by `robots.txt`, or unverified
- **THEN** the catalog MUST NOT add guessed or scraping-based direct-portal entries for it; such employers MAY be seeded only through a compliant official API connector (such as `serpapi_google_jobs`) with `enabled: false` and explicit quota-safe defaults

#### Scenario: Existing installs receive new default companies without overwriting local edits
- **WHEN** `seed_defaults` runs against an existing database that lacks Ericsson, Oracle, Ford, Ribbon Communications, A10 Networks, Uber, NetApp, Todyl, DriveNets, AppLogic Networks, Google, AMD, Meta, GitHub, Keysight, Molex, or Siemens while holding edited existing company rows
- **THEN** the missing new defaults MUST be inserted and all existing company rows MUST keep their stored name, connector config, enabled state, and other fields

## ADDED Requirements

### Requirement: API Rejection of Secret Keys in SerpApi Connector Config
The company management API SHALL reject any `api_key` key inside `connector_config_json` for `serpapi_google_jobs` companies with HTTP `422 Unprocessable Entity` so secrets are never persisted in SQLite or passed in company payloads.

#### Scenario: Create, update, and test endpoints reject api_key in serpapi_google_jobs config
- **WHEN** a client sends `connector_config_json` containing `"api_key"` to `POST /api/v1/companies`, `POST /api/v1/companies/test`, or `PATCH /api/v1/companies/{id}` (whether `connector_type: "serpapi_google_jobs"` is supplied in the payload or inherited from the existing company record)
- **THEN** the API MUST return `422 Unprocessable Entity` with a `detail` message instructing the user to set `OUTWALL_SERPAPI_API_KEY` in `.env`, without writing to the database or making outbound HTTP requests
