# Spec Delta

## MODIFIED Requirements

### Requirement: Additive Default Company Seeding
Startup seeding SHALL add default catalog companies whose IDs are missing from `companies` without modifying, re-enabling, or deleting existing company rows, and the default catalog SHALL include verified config-only entries for target employers on existing connectors.

#### Scenario: Existing catalog gains missing defaults without overwriting edits
- **WHEN** `seed_defaults` runs against a database whose `companies` table contains edited defaults, a removed default company, and a custom company
- **THEN** the missing default company MUST be inserted with its defaults, while edited default rows and custom rows MUST keep their existing name, connector config, enabled state, and other fields

#### Scenario: Verified config-only companies are seeded on supported connectors
- **WHEN** `seed_defaults` runs against an empty companies table with the default seed file
- **THEN** the catalog MUST include verified entries for Ericsson on `eightfold` (with `host` and `domain`), Oracle on `oracle_recruiting` (with `host` and `site_number`), Ford on `oracle_recruiting` (with the verified Oracle host behind `apply.ford.com` and `site_number: "CX_1"`), Ribbon Communications on `workday` (`tenant: "vhr_genband"`, `wd_instance: "wd1"`, `site: "ribboncareers"`), and A10 Networks on `workday` (`tenant: "osv_a10networks"`, `wd_instance: "wd503"`, `site: "A10CareerSite"`), and each entry MUST use only existing connector types with `enabled: true` and complete config values

#### Scenario: Only portal-verified entries enter the default catalog
- **WHEN** a candidate company's public portal configuration cannot be confirmed (for example the NetApp Workday board at `netapp.wd1` is not public or does not match the TalentBrew careers site)
- **THEN** that company MUST NOT be added to the default catalog, and no guessed or placeholder host, domain, site number, tenant, or site value MUST be added for it

#### Scenario: Existing installs receive new default companies without overwriting local edits
- **WHEN** `seed_defaults` runs against an existing database that lacks the new Ericsson, Oracle, Ford, Ribbon Communications, or A10 Networks rows while holding edited existing company rows
- **THEN** the missing new defaults MUST be inserted and all existing company rows MUST keep their stored name, connector config, enabled state, and other fields
