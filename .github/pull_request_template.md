## Summary
<!-- Concise overview of what this PR delivers and why. -->

- **OpenSpec Change / Slice:** `openspec/changes/<change-name>/` (or `N/A` for repo/chore changes)

## What Changed
<!-- Bullet list of key changes (schema, connectors, API endpoints, tests, docs, config). -->
- 

## Verification
<!-- Commands run and observed results (tests, linter, spec validation, OpenAPI export). -->
- [ ] Offline test suite passes (`pytest` — zero live network calls)
- [ ] Linter / static checks pass (`ruff check`)
- [ ] All CI checks pass locally (`make check`: `ruff check`, offline `pytest`, Alembic migration, OpenAPI drift; plus `make web-check` when touching `web/`) and new tests are covered by `.github/workflows/ci.yml`
- [ ] Specs / tasks updated and validated (`openspec validate`, if applicable)

## Checklist
- [ ] Branch follows naming convention (`feat/<name>` for slices/features) and is branched/rebased on latest `origin/main`
- [ ] Branch is scoped to a single cohesive slice/change
- [ ] Every commit uses Conventional Commits with subject line <= 72 characters (clean for rebase merge)
- [ ] No personal resumes, PII, `.env` secrets, or local `.db` files included
- [ ] Unlisted salaries remain preserved (`unlisted`), never auto-rejected (if touching filtering)

## Notes for Reviewer
<!-- Optional: trade-offs, follow-ups, migration notes, or screenshots. -->
