# Spec Delta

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

#### Scenario: Apple and Amazon career URLs parse as broad portals
- **WHEN** a client submits a `jobs.apple.com` or `amazon.jobs` / `www.amazon.jobs` URL to `POST /api/v1/companies/parse-url`
- **THEN** the API MUST return `200 OK` with `connector_type: "apple"` or `"amazon"`, `broad_portal: true`, and populated connector defaults (including extracted locale/query parameters when present)

#### Scenario: Unsupported or malformed career URL returns 422 with clear guidance
- **WHEN** a client submits a blank string, non-HTTP(S) scheme, unknown career host (e.g., `https://example.com/careers`), or incomplete ATS URL missing its board/site identifier (including an Oracle `*.oraclecloud.com` URL without a `/sites/<site_number>` segment)
- **THEN** `POST /api/v1/companies/parse-url` MUST return `422 Unprocessable Entity` with a clear `detail` message naming the supported ATS URL formats

## ADDED Requirements

### Requirement: Additive Default Company Seeding
Startup seeding SHALL add default catalog companies whose IDs are missing from `companies` without modifying, re-enabling, or deleting existing company rows.

#### Scenario: Existing catalog gains missing defaults without overwriting edits
- **WHEN** `seed_defaults` runs against a database whose `companies` table contains edited defaults, a removed default company, and a custom company
- **THEN** the missing default company MUST be inserted with its defaults, while edited default rows and custom rows MUST keep their existing name, connector config, enabled state, and other fields
