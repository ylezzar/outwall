# Spec Delta

## Purpose

Extend deterministic offline career URL auto-fill for Rippling, UKG Pro Recruiting, and Google Careers, and add the 6 verified employer entries to the additive default company catalog.

## MODIFIED Requirements

### Requirement: Deterministic Career URL Auto-Fill Parser
The API SHALL expose `POST /api/v1/companies/parse-url` accepting `{url}` and deterministically parsing supported public ATS career URLs offline (zero outbound HTTP requests) into `{id, name, connector_type, connector_config_json, broad_portal}` or returning `422 Unprocessable Entity` for unsupported URLs.

#### Scenario: Greenhouse, Lever, Ashby, and SmartRecruiters URLs parse deterministically
- **WHEN** a client submits a Greenhouse (`boards.greenhouse.io/<token>` or `job-boards.greenhouse.io/<token>`), Lever (`jobs.lever.co/<site>`), Ashby (`jobs.ashbyhq.com/<job_board_name>`), or SmartRecruiters (`jobs.smartrecruiters.com/<company_identifier>` or `careers.smartrecruiters.com/<company_identifier>`) URL to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with a valid slug `id` (`^[a-z0-9][a-z0-9_-]*$`), derived `name`, `broad_portal: false`, matching `connector_type`, and exact extracted `connector_config_json` (`board_token`, `site`, `job_board_name`, or `company_identifier`)

#### Scenario: Workday URLs parse tenant, wd_instance, and site with or without locale prefix
- **WHEN** a client submits `https://<tenant>.<wd_instance>.myworkdayjobs.com/(?:[a-z]{2}(?:-[a-zA-Z]{2})?/)?<site>` or `https://<wd_instance>.myworkdaysite.com/(?:[a-z]{2}(?:-[a-zA-Z]{2})?/)?recruiting/<tenant>/<site>` (including optional `/job/...` subpaths) to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "workday"`, `broad_portal: false`, and `connector_config_json` containing `tenant`, `wd_instance`, `site`, `search_text`, `limit`, and `max_pages` without mistaking a lowercase site name for a locale; hyphenated host labels on `myworkdayjobs.com` MUST map to underscore tenant IDs (`vhr-genband` → `vhr_genband`), and `myworkdaysite.com` drafts MUST include `host: "<wd_instance>.myworkdaysite.com"`

#### Scenario: Oracle Recruiting Cloud URLs parse host and site number
- **WHEN** a client submits an Oracle Recruiting Cloud URL such as `https://fa-extu-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/requisitions` to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "oracle_recruiting"`, `broad_portal: false`, and `connector_config_json` containing `host`, `site_number` (e.g., `CX_1`), `search_text`, `limit`, and `max_pages`

#### Scenario: Rippling URLs parse board slug deterministically
- **WHEN** a client submits `https://ats.rippling.com/<slug>` (with optional `/jobs` or `/jobs/<id>` subpath) to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "rippling"`, `broad_portal: false`, valid derived `id` and `name`, and `connector_config_json: { "slug": "<slug>" }`

#### Scenario: UKG Pro Recruiting URLs parse host, tenant, and board ID
- **WHEN** a client submits `https://<host>/<tenant>/JobBoard/<board_id>` where `<host>` matches `*.ultipro.com` or `*.ultipro.ca` (with optional query parameters or subpaths) to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "ukg_pro"`, `broad_portal: false`, and `connector_config_json` containing `host`, `tenant`, `board_id`, `search_text`, `limit`, and `max_pages`

#### Scenario: Google Careers URLs parse as a broad google_careers portal
- **WHEN** a client submits a `careers.google.com` or `www.google.com/about/careers/...` (or `google.com/about/careers/...`) URL to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `id: "google"`, `name: "Google"`, `connector_type: "google_careers"`, `broad_portal: true`, and default `connector_config_json` (`query`, `employer`, `max_jobs`)

#### Scenario: Apple and Amazon career URLs parse as broad portals
- **WHEN** a client submits a `jobs.apple.com` or `amazon.jobs` / `www.amazon.jobs` URL to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "apple"` or `"amazon"`, `broad_portal: true`, and populated connector defaults (including extracted locale/query parameters when present)

#### Scenario: Unsupported or malformed career URL returns 422 with clear guidance
- **WHEN** a client submits a blank string, non-HTTP(S) scheme, unknown career host (e.g., `https://example.com/careers`), or incomplete ATS URL missing its board/site identifier (including an Oracle `*.oraclecloud.com` URL without `/sites/<site_number>`, `ats.rippling.com` without `<slug>`, or `recruiting2.ultipro.com` without `/<tenant>/JobBoard/<board_id>`)
- **THEN** `POST /api/v1/companies/parse-url` MUST return `422 Unprocessable Entity` with a clear `detail` message naming the supported ATS URL formats

### Requirement: Additive Default Company Seeding
Startup seeding SHALL add default catalog companies whose IDs are missing from `companies` without modifying, re-enabling, or deleting existing company rows, and the default catalog SHALL include verified entries for target employers on supported connectors.

#### Scenario: Existing catalog gains missing defaults without overwriting edits
- **WHEN** `seed_defaults` runs against a database whose `companies` table contains edited defaults, a removed default company, and a custom company
- **THEN** the missing default company MUST be inserted with its defaults, while edited default rows and custom rows MUST keep their existing name, connector config, enabled state, and other fields

#### Scenario: Verified config-only companies are seeded on supported connectors
- **WHEN** `seed_defaults` runs against an empty companies table with the default seed file
- **THEN** the catalog MUST include verified entries for Ericsson on `eightfold` (with `host` and `domain`), Oracle on `oracle_recruiting` (with `host` and `site_number`), Ford on `oracle_recruiting` (with the verified Oracle host behind `apply.ford.com` and `site_number: "CX_1"`), Ribbon Communications on `workday` (`tenant: "vhr_genband"`, `wd_instance: "wd1"`, `site: "ribboncareers"`), and A10 Networks on `workday` (`tenant: "osv_a10networks"`, `wd_instance: "wd503"`, `site: "A10CareerSite"`), and each entry MUST use only existing connector types with `enabled: true` and complete config values

#### Scenario: Verified extended connector companies are seeded with live-checked configs
- **WHEN** `seed_defaults` runs against an empty companies table with the default seed file
- **THEN** the catalog MUST also include enabled entries for Uber (`id: "uber"`, `oracle_recruiting`, `host: "iaziqy.fa.ocs.oraclecloud.com"`, `site_number: "CX_1"`, `broad_portal: true`), NetApp (`id: "netapp"`, `eightfold`, `host: "netapp.eightfold.ai"`, `domain: "netapp.com"`, `api_mode: "apply_v2"`, `broad_portal: true`), Todyl (`id: "todyl"`, `rippling`, `slug: "todyl-inc"`, `broad_portal: false`), DriveNets (`id: "drivenets"`, `comeet`, `company_uid: "72.006"`, non-empty public `token`, `broad_portal: false`), AppLogic Networks (`id: "applogicnetworks"`, `ukg_pro`, `host: "recruiting2.ultipro.com"`, `tenant: "PRO1053PROC"`, `board_id: "d6eed263-4950-420d-b9f8-5b1a441c931e"`, `broad_portal: false`), and Google (`id: "google"`, `google_careers`, `max_jobs: 500`, `broad_portal: true`), and MUST omit `palantir` from defaults, totaling 56 seeded default companies

#### Scenario: Only portal-verified entries enter the default catalog
- **WHEN** a candidate company's public portal is blocked, challenged, disallowed by `robots.txt`, or unverified (such as AMD, GitHub, Keysight, Meta, Molex, and Siemens)
- **THEN** that company MUST NOT be added to the default catalog, and no guessed or placeholder config values MUST be added for it

#### Scenario: Existing installs receive new default companies without overwriting local edits
- **WHEN** `seed_defaults` runs against an existing database that lacks the new Ericsson, Oracle, Ford, Ribbon Communications, A10 Networks, Uber, NetApp, Todyl, DriveNets, AppLogic Networks, or Google rows while holding edited existing company rows
- **THEN** the missing new defaults MUST be inserted and all existing company rows MUST keep their stored name, connector config, enabled state, and other fields
