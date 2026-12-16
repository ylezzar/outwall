# Outwall

> *Beyond the job-board walls.* High-signal job discovery, regional salary-parity filtering, AI fit & dealbreaker scoring, Dossier-grounded resume tailoring, and application tracking — built API-first for Web (PWA), macOS, and iOS.

## Domain Glossary

| Term | Meaning |
| --- | --- |
| **Expedition** | A manual or scheduled fetch + deterministic filter run across enabled company ATS portals, tracking funnel telemetry (`Fetched → Unseen → Territory Match → Pre-Filtered`). |
| **Territory** | A target region/metro paired with a local currency and tax/cost-of-living minimum base salary floor. |
| **Flare** | Triage verdict for a role:<br>🟢 **Green Flare** — High landing odds (Apply Now)<br>🟡 **Amber Flare** — Stretch / worth reviewing<br>🔴 **Red Flare** — Dealbreaker or mismatch (Skip) |
| **Dossier** | Structured candidate profile (role archetypes, verified skills, work authorization, and explicit non-experience guardrails). |

## Architecture Overview

- **Backend API (`backend/`):** Python 3.12+ **FastAPI**, SQLAlchemy 2.0 + Alembic, Pydantic v2, OpenAPI 3.1 contract. SQLite by default for local Day-1 use; Postgres-ready schema cleanly separating **Shared Ingestion** (`companies`, `jobs`, `expeditions`) from **User-Scoped State** (`users`, `territories`, `dossiers`, `evaluations`, `applications`, `tailored resumes`).
- **Phase 1 Client (`web/`):** Responsive React + TypeScript + Vite + Tailwind **PWA** (installable in browser, macOS Dock, and iOS Home Screen) with a dark-first Slate UI and Emerald/Amber/Crimson flare badges.
- **Phase 2 Client (`apple/` — planned):** Shared **SwiftUI** macOS + iOS native app wired to the same OpenAPI 3.1 spec.

## Spec-Driven Development (OpenSpec) Roadmap

1. **`01-core-api-ingestion`** *(Complete)*: FastAPI core, multi-tenant-ready DB schema, 7 public ATS connectors, deterministic territory/title/keyword/salary-floor engine, and REST endpoints.
2. **`02-flare-scoring-engine`** *(Complete)*: Pluggable LLM scorer (Gemini / OpenAI / Anthropic / local / manual batch) enforcing Dossier guardrails and Green/Amber/Red flare verdicts.
3. **`03-scout-hq-web-pwa`** *(Complete)*: Keyboard-driven PWA triage dashboard (`j`/`k` navigation, flare filters, JD + gap inspector, application tracker).
4. **`04-resume-tailoring-studio`** *(Planned)*: Dossier-grounded resume tailoring studio for target roles (truthful bullet & keyword tailoring honoring `non_experience_guardrails`, diff/review workflow in Scout HQ Web PWA, and LaTeX/PDF export).
5. **`05-scheduled-expeditions`** *(Planned)*: Recurring background sync, diffing, and daily digest notifications.
6. **`06-apple-native-swiftui`** *(Planned)*: Shared macOS + iOS SwiftUI app.

## Development & Testing

```bash
# Set up virtualenv & dev dependencies
make install

# Install Web PWA dependencies
make web-install

# Run all backend CI checks locally (ruff, offline pytest, Alembic check, OpenAPI drift)
make check

# Run all Web PWA CI checks locally (types, lint, typecheck, Vitest, build, Playwright)
make web-check

# Start local FastAPI server (Swagger UI at http://localhost:8000/docs)
make dev

# Start Vite dev server for web/ on port 5173
make web-dev

# Optional live ATS smoke test against a running local server
make smoke-live
```

## OpenSpec Workflow

```bash
# Inspect status & validate specs
openspec status --change 04-resume-tailoring-studio
openspec validate --all

# In Antigravity / your coding agent:
# 1. Review & refine proposal/specs/design/tasks
# 2. /openspec-apply-change 04-resume-tailoring-studio
# 3. /openspec-archive 04-resume-tailoring-studio
```

*(Never commit personal resumes, PII, `.env` secrets, or local `.db` files to this repository.)*
