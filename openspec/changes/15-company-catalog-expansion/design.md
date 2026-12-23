# Design

## Context

See [proposal.md](proposal.md) for motivation. Outwall registers 9 connector
types (`apple`, `amazon`, `eightfold`, `workday`, `greenhouse`, `lever`,
`ashby`, `oracle_recruiting`, `smartrecruiters`). Companies are data rows in
`backend/seed/defaults.json` with `connector_type` and
`connector_config_json`; `seed_defaults` inserts only company IDs that are
missing, so new default companies reach fresh and existing local catalogs on
startup without overwriting user edits.

The previous slice added the Oracle Recruiting Cloud and Eightfold connectors
and the Workday underscore-tenant and `myworkdaysite.com` support. The target
employers in this slice need only verified config entries on those existing
connectors.

## Goals / Non-Goals

**Goals:**
- Add verified config-only catalog entries for Ericsson, Oracle, Ford, Ribbon
  Communications, A10 Networks, and NetApp (only if its Workday board is
  verified public).
- Keep each entry's config shape aligned with the connector defaults used by
  the guided company form.
- Lock the catalog invariants with offline seed and API tests.

**Non-Goals:**
- New connector types, connector code changes, or URL parser changes.
- HTML scraping, legacy Eightfold apply endpoints, or Cloudflare-protected
  routes.
- Web, Apple, OpenAPI, migration, scoring, filtering, or tailoring changes.
- Adding AMD, Todyl, AppLogic Networks, DriveNets, or Uber entries that need
  new work or unverified routes.

## Decisions

### 1. Data-only catalog entries with existing connector types
- **Decision:** Add entries to `backend/seed/defaults.json` only, using the
  existing `eightfold`, `oracle_recruiting`, and `workday` connectors.
- **Why:** The connector implementations already normalize these platform
  payloads; adding companies stays a data change with zero per-company code.
- **Shape:** Reuse the exact config keys and defaults already used by the
  seeded Microsoft/Qualcomm (`eightfold`), Akamai/Nokia/Fortinet/Infoblox
  (`oracle_recruiting`), and Workday entries, so the web form hydrates them
  without special handling.

### 2. Candidate entries and verification gate
- **Decision:** Before adding an entry, verify the public endpoint with the
  existing connector `check` path (or equivalent public GET) and record the
  confirmed values in `defaults.json`. Add only verified entries.
- **Candidates:**
  - **Ericsson — `eightfold`:** confirm the PCSX `host` and employer `domain`
    against the public Ericsson careers portal. Suggested config:
    `host`, `domain`, `search_text: ""`, `location: ""`, `max_pages: 10`.
  - **Oracle — `oracle_recruiting`:** confirm `site_number` for the public
    `eeho.fa.us2.oraclecloud.com` host. Suggested config: `host`,
    `site_number`, `search_text: ""`, `limit: 100`, `max_pages: 3`.
  - **Ford — `oracle_recruiting`:** confirm the Oracle host behind
    `apply.ford.com` and the `CX_1` site identifier. Suggested config:
    `host`, `site_number: "CX_1"`, `search_text: ""`, `limit: 100`,
    `max_pages: 3`.
  - **Ribbon Communications — `workday`:** `tenant: "vhr_genband"`,
    `wd_instance: "wd1"`, `site: "ribboncareers"`, `search_text: ""`,
    `limit: 20`, `max_pages: 5`. Verify the CXS board answers for these
    values; the host derives as `vhr-genband.wd1.myworkdayjobs.com`.
  - **A10 Networks — `workday`:** `tenant: "osv_a10networks"`,
    `wd_instance: "wd503"`, `site: "A10CareerSite"`, `search_text: ""`,
    `limit: 20`, `max_pages: 5`. Verify the CXS board answers; the host
    derives as `osv-a10networks.wd503.myworkdayjobs.com`.
  - **NetApp — conditional `workday`:** check whether the `netapp.wd1`
    Workday board is public and matches the `apply.netapp.com` TalentBrew
    front end (confirm tenant, wd_instance, and site). Add a Workday entry
    only if confirmed; otherwise omit it and note the result in the change.
- **Why:** Guessed hosts, site numbers, or domains produce 403/404/422 errors
  and pollute the catalog; the verification gate keeps defaults trustworthy.
- **Assumptions to verify:** Oracle and Ford site numbers; Ericsson host and
  domain; NetApp workday availability. `broad_portal` is `true` for companies
  with large multi-discipline career boards (consistent with existing broad
  eightfold/oracle entries) and `false` for narrow or specialized boards;
  enable every verified entry.
- **Verification result (2026-12-23):** confirmed public endpoints for Ericsson
  (`jobs.ericsson.com`, domain `ericsson.com`, PCSX count 473), Oracle
  (`eeho.fa.us2.oraclecloud.com`, `CX_45001`, total 3372), Ford
  (`efds.fa.em5.oraclecloud.com`, `CX_1`, total 805), Ribbon
  (`vhr_genband`/`wd1`/`ribboncareers`, total 7), and A10
  (`osv_a10networks`/`wd503`/`A10CareerSite`, total 35). NetApp is omitted:
  `apply.netapp.com` does not resolve, its `careers.netapp.com` TalentBrew
  page links to Eightfold (`netapp.eightfold.ai`, domain `netapp.com`), and no
  public `netapp.wd1` Workday board could be confirmed. An Eightfold entry for
  NetApp can be considered in a later slice.

### 3. Test coverage
- **Seed tests:** update `backend/tests/test_schema_and_seed.py` expected
  company count and per-company config assertions for each added entry, and
  keep the additive no-overwrite test passing.
- **API tests:** update `backend/tests/test_api_integration.py` expected
  company count and assert the new IDs are returned by
  `GET /api/v1/companies`.
- **Connector compatibility:** parse the new seed configs through the existing
  connector classes against local fixtures (for example a Ribbon underscore
  tenant and A10 `wd503` host derivation) so config shape is verified offline
  with zero live network calls in CI.
- All tests run under existing `make check` and `.github/workflows/ci.yml`
  jobs; no new test file needs wiring.

## Failure Modes & Idempotency Guarantees

- **Shared vs user-scoped tables:** This change touches only the shared
  `companies` catalog seed data. User-scoped tables (`users`, `territories`,
  `dossiers`, `user_schedules`, `user_job_states`, `tailor_sessions`) and
  shared `jobs`/`expeditions` schemas are unchanged; no Alembic migration is
  needed.
- **Idempotency:** `seed_defaults` skips existing company IDs, so reruns never
  overwrite local edits, disabled flags, or custom configs. Re-running an
  expedition deduplicates jobs by `(company_id, external_id)` as before.
- **Fault isolation:** A bad config on a newly added company surfaces as a
  company-scoped `ConnectorError` in `stats_json.errors[company_id]` and never
  stops the expedition; the verification gate prevents adding entries with
  wrong values.
- **Rate limits and compliance:** All connector requests remain public GET or
  Workday CXS POST through `PoliteHttpClient` with per-host pacing and no
  challenge bypass. Cloudflare-protected routes are excluded.

## Risks / Trade-offs

- [Public portal values change or differ by locale] → Verify each portal
  during implementation; configs stay editable in the company UI; connector
  config errors are actionable.
- [NetApp's board may not be public on Workday] → Conditional entry; omit if
  unverified rather than adding a non-working seed row.
- [Seed tests hard-code counts] → Update counts and add per-entry assertions;
  the additive seeding test keeps verifying no-overwrite behavior.
- [Existing local databases already have some target IDs with other configs]
  → Additive seeding preserves existing rows by design; users can edit them in
  the company modal.

## Migration Plan

1. Deploy the backend with the updated seed file; no schema migration.
2. Fresh installs seed all verified entries. Existing installs gain missing
   entries on the next startup `seed_defaults` run without touching existing
   rows; users can also add them through the Add Company modal.
3. Rollback: revert the seed data and test changes; already-seeded company
   rows remain valid data.
