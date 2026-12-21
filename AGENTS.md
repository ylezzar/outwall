# Outwall Repository Guidelines

## Git Workflow & Pull Requests

- **Branch Naming Convention:**
  - Always use `feat/<name>` for OpenSpec slices and feature PRs—including both OpenSpec planning-artifact PRs and implementation PRs (for example, `feat/03-scout-hq-web-pwa`). Do not create `docs/...` branches for OpenSpec slices.
  - Use `chore/<name>` for standalone repository/CI maintenance and `fix/<name>` for standalone bugfixes.
  - Never commit directly to `main`.
- **Base Every Branch & PR on Latest `origin/main`:**
  - Always run `git fetch origin` and branch from (or rebase onto) the latest `origin/main` before committing, pushing, or creating/updating a Pull Request so PRs are never behind `main`.
- **Commits & Merge Strategy:**
  - Use Conventional Commits with subject lines `<= 72` characters (target `<= 68`) and body text wrapped at `72` characters.
  - Keep commit history clean and self-contained for rebase-and-merge PRs.
  - Fill out `.github/pull_request_template.md` for every Pull Request.
  - Do not add AI attribution to commits or Pull Requests. Leave out any `Generated with Freebuff` line and any `Co-Authored-By: Freebuff` trailer. Use the user's name only.
  - Never push without explicit user instruction.

## Hard Guardrails

- Query public ATS APIs only; respect per-host concurrency/rate limits; never bypass CAPTCHAs or bot gates.
- All automated tests must run offline using recorded/mocked JSON fixtures—zero live network calls in CI.
- Unlisted salaries (`unlisted`) are always preserved and never auto-rejected.
- Resume tailoring must stay strictly grounded in the user's verified Dossier and honor `non_experience_guardrails` (`do_not_claim`); never fabricate skills, employers, titles, dates, metrics, or credentials.
- Never commit personal resumes (`.yaml`, `.yml`, `.pdf`, `.docx`, or personal `.tex`), PII, `.env` secrets, or local `.db` files to git.
- Ensure all new tests are wired into `.github/workflows/ci.yml` and `Makefile` (`make check` / `make web-check`).
