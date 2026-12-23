# Proposal

## Why

Outwall now has connectors for Oracle Recruiting Cloud, Eightfold, and
Workday, including underscore tenants, but several target employers are not in
the default catalog. Adding them does not need new connector code: each portal
runs on one of the existing platform families and only needs a verified
catalog entry.

## What Changes

**In Scope:**
- **Config-only seed entries:** add Ericsson (Eightfold), Oracle (Oracle
  Recruiting Cloud), Ford (Oracle Recruiting Cloud), Ribbon Communications
  (Workday), and A10 Networks (Workday) to `backend/seed/defaults.json` after
  verifying each host, domain, site number, tenant, and site against the
  public careers portal.
- **NetApp verification:** check whether the NetApp Workday board at
  `netapp.wd1` is public and matches the TalentBrew front end; add a Workday
  seed entry only if verified, otherwise leave it out.
- **Seed coverage tests:** extend seed and API tests for the new company IDs,
  configs, connector types, and additive seeding behavior.
- **Offline config compatibility tests:** verify each new entry's config
  parses and normalizes with the existing connectors against local fixtures;
  no live network calls in tests.

**Out of Scope:**
- No new connector types or connector code changes. New work for AMD (custom
  JSON feed), Todyl (Rippling), AppLogic Networks (UKG Pro), DriveNets
  (Comeet), and Uber's Oracle board investigation is deferred to a later
  slice.
- No use of Cloudflare-protected routes (for example `jobs.uber.com`).
- No web, Apple, API schema, database migration, or OpenAPI changes.
- No changes to scoring, filtering, salary handling, or resume tailoring.

## Capabilities

### New Capabilities
<!-- None: this slice only adds verified seed data on existing connectors. -->

### Modified Capabilities
- `expedition-api`: extend the additive default company seeding requirement
  with the verified config-only catalog entries and their invariants.

## Impact

- **Backend:** `backend/seed/defaults.json`, `backend/tests/test_schema_and_seed.py`,
  and `backend/tests/test_api_integration.py`; optional fixture-based
  connector compatibility tests in `backend/tests/test_connectors.py`.
- **Database and API:** no schema, migration, or API contract changes.
- **Clients:** no web or Apple changes; company lists are served dynamically
  and existing installs receive missing default companies on startup.
