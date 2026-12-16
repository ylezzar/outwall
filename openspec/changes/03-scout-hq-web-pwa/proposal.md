# Proposal

## Why

Slices 1 (`01-core-api-ingestion`) and 2 (`02-flare-scoring-engine`) deliver the backend ingestion, deterministic regional salary-parity filtering, candidate Dossier management, Flare AI scoring, and triage persistence APIs, but users still lack a fast, visual, keyboard-driven command center to review scored roles, trigger expeditions, tune compensation floors, and maintain their Dossier across desktop and mobile devices. Building the Phase 1 Web App / PWA (`03-scout-hq-web-pwa`) unlocks day-to-day triage at Linear-style speed while staying strictly anchored to the backend's OpenAPI 3.1 contract.

## What Changes

Introduce **Slice 3 (`03-scout-hq-web-pwa`)** — a responsive React + TypeScript + Vite + Tailwind CSS v4 Web App and installable Progressive Web App under `web/`, plus minimal additive backend query/CORS support.

*(Contract path note: the repository's canonical OpenAPI 3.1 file exported by `backend/src/outwall/export_openapi.py` lives at `docs/openapi.json` rather than `backend/docs/openapi.json`; `web/` type generation reads `../docs/openapi.json`. Implementation also depends on `02-flare-scoring-engine` being merged into `main` first so `docs/openapi.json` contains all Stage-3 Dossier, Flare scoring, and job status schemas.)*

**In Scope:**
- **OpenAPI-Driven TypeScript Client (`web/`):** Scaffold `web/` with React 19, TypeScript (strict mode), Vite, Tailwind CSS v4 (`@tailwindcss/vite`), React Router, and TanStack Query. Generate TypeScript types directly from `docs/openapi.json` via `openapi-typescript` (`web/src/api/generated.ts`) with an automated drift check (`check:types`), wrapped by a typed HTTP client (`web/src/api/client.ts`).
- **Slate Scout Regiment Design System:** Dark-first Slate UI (`#090d16` / `#0f172a` surfaces, crisp 1px `#1e293b` borders, tabular monospace metrics) paired with high-contrast Emerald (`Green Flare`), Amber (`Amber Flare`), and Crimson (`Red Flare`) semantic badges, a subtle minimalist geometric wing SVG mark, and clean, accessible copy suitable for both theme-aware and non-anime users.
- **Four Responsive Views:**
  1. **Flare Feed (Home):** Tabs for `Green Flares`, `Amber Flares`, `Saved`, `Applied`, and `Red Flares`; filters for Territory, Company, Salary Status (`meets_floor`, `straddles_floor`, `unlisted`, `below_floor`), and debounced Search; split-pane job list and inspector showing full JD, `Why Fit`, `Main Gap`, `Dealbreakers`, `Tailor Angle` (`resume_angle`), salary-vs-floor status, notes editor, and triage actions; keyboard shortcuts (`j`/`k` navigate, `s` save, `a` mark applied, `x` dismiss, `o` open posting, `/` focus search, `?` shortcut help overlay) suppressed when focus is inside inputs.
  2. **Expeditions:** "Launch Expedition" control (all enabled companies or selected subset + `max_batch`), optional "Score Pending Flares" trigger (`POST /api/v1/expeditions/{id}/score`), live funnel telemetry card (`Fetched → Unseen → Territory → Pre-Filtered → Flares`, plus `salary_rejected` and Stage-3 Green/Amber/Red counts), expedition run history with per-company errors, and Company source health checks (`POST /api/v1/companies/check`) with enable/disable toggles (`PATCH /api/v1/companies/{id}`).
  3. **Territories & Comp Floors:** Edit target regions and regional minimum base salaries (`CAD`/`USD`), currency, priority, location match/exclude patterns, and state abbreviation via `GET`/`PUT /api/v1/territories`.
  4. **Dossier:** View/edit candidate profile (`headline`, `summary`, `work_authorization`, `role_archetypes`, categorized `skills` / `verified_skills`, `experience_highlights`, `verified_facts`, and `non_experience_guardrails`), incremental quick-add (`PATCH /api/v1/dossier`), full save (`PUT /api/v1/dossier`), and runtime YAML import (`POST /api/v1/dossier/import-yaml`) via file picker, drag-and-drop, or pasted YAML.
- **Installable PWA & Offline App Shell:** Configure `web/public/manifest.webmanifest`, geometric wing vector + raster app icons (`192x192`, `512x512`, `maskable`, and `180x180` Apple touch icon), iOS/macOS web-app meta tags in `web/index.html`, and a Service Worker precaching static shell assets (`vite-plugin-pwa`) while bypassing cache for `/api/*` and `/health` and displaying an explicit offline banner when disconnected—cleanly installable into the macOS Dock (Safari & Chrome) and iOS Home Screen.
- **Additive Backend API Delta:** Add optional `salary_status` query parameter (`meets_floor` | `straddles_floor` | `unlisted` | `below_floor`) to `GET /api/v1/jobs`, add configurable `OUTWALL_CORS_ORIGINS` + FastAPI `CORSMiddleware` in `backend/src/outwall/`, and refresh `docs/openapi.json`.
- **Offline Mocked Smoke & Unit Tests:** Add Vitest + React Testing Library component/hook tests and Playwright E2E smoke tests using deterministic JSON fixtures typed against generated OpenAPI schemas (zero live network calls), plus `Makefile` targets and CI `web-checks` job.

**Out of Scope (deferred to Slices 4–5 or later):**
- Recurring background expedition scheduler, worker queues, and daily push/email digest notifications (`04-scheduled-expeditions`).
- Native macOS and iOS SwiftUI application (`05-apple-native-swiftui`).
- Multi-user login/OAuth flows (Day 1 continues using backend `local-default` user scoping; query cache and client abstractions stay user-boundary clean).
- Offline mutation queuing / background sync while disconnected (the installed PWA renders its offline shell and a connectivity warning, and requires API connectivity for live fetches and mutations).
- Light-mode theme toggle and tailored resume PDF/LaTeX export.

## Capabilities

### New Capabilities
- `scout-hq-web-app`: Responsive React + TypeScript + Tailwind Scout HQ dashboard wired to OpenAPI-generated types (`Flare Feed`, `Expeditions`, `Territories & Comp Floors`, `Dossier`, keyboard triage shortcuts, and mocked-fixture Vitest/Playwright tests).
- `pwa-shell-and-install`: Installable PWA manifest, macOS/iOS icon & meta-tag configuration, and Service Worker offline app shell with network-only API boundary.

### Modified Capabilities
- `expedition-api`: Add optional `salary_status` filtering to `GET /api/v1/jobs` and configurable CORS origins (`OUTWALL_CORS_ORIGINS`) for local/self-hosted Web PWA clients.

## Impact

- **Prerequisite:** Merge `feat/02-flare-scoring-engine` into `main` so `docs/openapi.json` includes Stage-3 Dossier, scoring, and job status schemas.
- **New directory:** `web/` (`package.json`, `vite.config.ts`, `tsconfig.json`, `index.html`, `public/`, `src/`, `e2e/`).
- **Backend updates:** Minor additive updates in `backend/src/outwall/api/routes_jobs.py`, `backend/src/outwall/config.py`, `backend/src/outwall/main.py`, `backend/tests/`, and refreshed `docs/openapi.json`.
- **Tooling & CI:** New `web-*` targets in `Makefile`, `web-checks` job in `.github/workflows/ci.yml`, and Playwright artifact ignores in `.gitignore`.
