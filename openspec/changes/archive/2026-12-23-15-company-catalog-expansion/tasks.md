# Tasks

## 1. Verify candidate portals

- [x] 1.1 Verify the public portal configs using read-only public endpoints that respect per-host pacing and never bypass challenges: Ericsson `eightfold` (confirm PCSX `host` and employer `domain`); Oracle `oracle_recruiting` (confirm `site_number` on `eeho.fa.us2.oraclecloud.com`); Ford `oracle_recruiting` (resolve the Oracle host behind `apply.ford.com` and confirm `site_number: "CX_1"`); Ribbon Communications `workday` (confirm `tenant: "vhr_genband"`, `wd_instance: "wd1"`, `site: "ribboncareers"` at `vhr-genband.wd1.myworkdayjobs.com`); and A10 Networks `workday` (confirm `tenant: "osv_a10networks"`, `wd_instance: "wd503"`, `site: "A10CareerSite"` at `osv-a10networks.wd503.myworkdayjobs.com`); record each confirmed config or mark the company unverified and omit it.
- [x] 1.2 Check whether the NetApp `netapp.wd1` Workday board is public and matches the `apply.netapp.com` TalentBrew careers site (confirm tenant, `wd_instance`, and `site`), and record the outcome in the change's design notes; add NetApp only if confirmed, otherwise leave it out without adding guessed values.

## 2. Seed catalog entries

- [x] 2.1 Add the verified config-only entries to `backend/seed/defaults.json` with slug IDs `ericsson`, `oracle`, `ford`, `ribbon`, and `a10networks` (plus `netapp` only if task 1.2 confirms it), using only existing connector types, the config keys/defaults documented in the design, `enabled: true`, and `broad_portal` set per the design; verify valid JSON, unique IDs, and that each `connector_type` is in `supported_connector_types()`.
- [x] 2.2 Extend `backend/tests/test_schema_and_seed.py` to assert the new company count (51, or 52 when NetApp is verified), each new ID's `connector_type`, full `connector_config_json`, and `enabled` state, and extend the additive seeding test to remove a new default and confirm it is restored while edited and custom rows keep their values; verify with `backend/.venv/bin/pytest backend/tests/test_schema_and_seed.py`.
- [x] 2.3 Update the seeded defaults assertions in `backend/tests/test_api_integration.py` for the new company count and confirm `GET /api/v1/companies` includes each new company ID with its connector type; verify with `backend/.venv/bin/pytest backend/tests/test_api_integration.py -k "seeded_defaults"`.

## 3. Offline connector config compatibility

- [x] 3.1 Add fixture-driven compatibility tests in `backend/tests/test_connectors.py` that load each newly added `defaults.json` entry, build it through `get_connector` with a mocked `PoliteHttpClient` using existing local fixtures (`eightfold_search.json`, `oracle_recruiting_list.json`, `workday_list.json`), and assert Ericsson's Eightfold request uses the confirmed `host` and `domain`, Oracle and Ford requests hit their confirmed ORC hosts with the configured `site_number` in the `findReqs` finder, Ribbon derives `vhr-genband.wd1.myworkdayjobs.com` with tenant `vhr_genband`, and A10 derives `osv-a10networks.wd503.myworkdayjobs.com` with tenant `osv_a10networks`; verify with `backend/.venv/bin/pytest backend/tests/test_connectors.py -k "seed_company_configs"`.

## 4. Integration verification

- [x] 4.1 Run `make check` (ruff lint, offline pytest, migrate-check, OpenAPI drift) and confirm every new test runs under the existing `Makefile` targets and `.github/workflows/ci.yml` jobs with zero live network calls, no schema migration, and no web or Apple changes.

## Workflow follow-up

- Work on branch `feat/15-company-catalog-expansion` created from (or rebased onto) the latest `origin/main` for planning and implementation commits; never commit slice work directly to `main`.
- Commit locally with Conventional Commit messages (subject <= 72 characters, details wrapped at 72) after each task group passes verification; never push without explicit user instruction.
- Archive the change after implementation, review, and `openspec validate --strict` pass.
