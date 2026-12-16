# Tasks

> **Prerequisite:** Merge `02-flare-scoring-engine` into `main` (or branch `feat/03-scout-hq-web-pwa` from it) so `docs/openapi.json` includes all Stage-3 Dossier, Flare scoring, and job status endpoints/schemas.

## 1. Backend API Delta & OpenAPI Refresh

- [ ] 1.1 Add optional `salary_status: Literal["meets_floor", "straddles_floor", "unlisted", "below_floor"] | None` query filtering to `GET /api/v1/jobs` in `backend/src/outwall/api/routes_jobs.py` and add configurable `cors_origins` (`OUTWALL_CORS_ORIGINS`, defaulting to local Vite dev/preview origins) + FastAPI `CORSMiddleware` in `backend/src/outwall/config.py` and `backend/src/outwall/main.py`; verify `ruff check backend` passes cleanly.
- [ ] 1.2 Add offline `pytest` coverage in `backend/tests/` verifying `GET /api/v1/jobs?salary_status=...` (valid values + `422` on invalid values) and CORS preflight/response headers, regenerate `docs/openapi.json` via `python -m outwall.export_openapi`, and verify `make check` passes.

## 2. Web Workspace Scaffold, OpenAPI Typegen & Typed API Client

- [ ] 2.1 Initialize `web/` with React 19, TypeScript (strict), Vite 6, Tailwind CSS v4 (`@tailwindcss/vite`), React Router v7, TanStack Query v5, and `lucide-react`, configure Vite `/api` and `/health` dev proxy (`VITE_API_PROXY_TARGET`), and add Playwright output ignores (`web/playwright-report/`, `web/test-results/`) to `.gitignore`; verify `npm run build` compiles the empty scaffold cleanly.
- [ ] 2.2 Configure `openapi-typescript` (`npm run gen:types` reading `../docs/openapi.json` to `web/src/api/generated.ts` and `npm run check:types` drift check), implement the typed HTTP client (`web/src/api/client.ts` with structured `ApiError`), TanStack Query hooks (`web/src/api/queries.ts`), and OpenAPI-typed deterministic fixture factory (`web/src/test/fixtures.ts`); verify `npx tsc --noEmit` and `npm run check:types` pass and client unit tests cover `200`/`404`/`422` error parsing.

## 3. Slate Scout Regiment Theme, Wing Mark & Responsive App Shell

- [ ] 3.1 Implement the dark-first Slate Scout Regiment theme (`#090d16` / `#0f172a` surfaces, `#1e293b` borders, tabular monospace metrics), minimalist geometric wing SVG mark (`ScoutWingMark`), semantic `FlareBadge` (`Green Flare` / `Amber Flare` / `Red Flare`), `SalaryBadge`, `OfflineBanner`, and responsive `AppShell` (desktop left navigation rail and mobile bottom bar across all 4 routes).
- [ ] 3.2 Configure Vitest + React Testing Library (`web/vitest.config.ts`, `web/src/test/setup.ts`) and add component tests verifying `AppShell` responsive links, `FlareBadge` variants, and `OfflineBanner` states; verify `npm test` passes.

## 4. Flare Feed (Home), Filters, Split-Pane Inspector & Keyboard Shortcuts

- [ ] 4.1 Implement **Flare Feed** (`web/src/features/flare-feed/`): 5 triage tabs (`Green Flares`, `Amber Flares`, `Saved`, `Applied`, `Red Flares`) mapped to deterministic `GET /api/v1/jobs` query params, filter bar (`Territory`, `Company`, `Salary Status`, debounced `Search`, clear filters), paginated job list, and responsive split-pane / mobile-drawer inspector calling `GET /api/v1/jobs/{id}` to show full JD (`description_text`), `Why Fit`, `Main Gap`, `Dealbreakers`, `Tailor Angle` (`resume_angle`), salary vs. territory floor, `notes` editor, and Save/Apply/Dismiss/Open actions.
- [ ] 4.2 Implement `useTriageShortcuts` (`j`/`k` navigate with scroll-into-view, `s` save, `a` mark applied, `x` dismiss + advance selection, `o` open posting in new tab with `noopener,noreferrer`, `/` focus search, `?` shortcut help modal) with automatic suppression inside inputs/textareas/selects/contenteditable and optimistic cache rollback on failed `PATCH /api/v1/jobs/{id}/status` mutations.
- [ ] 4.3 Write Vitest integration/component tests verifying tab query parameters, filter controls, inspector rendering (`Why Fit`, `Main Gap`, `Dealbreakers`, `Tailor Angle`, notes persistence), all keyboard shortcuts, input-focus suppression, and error rollback; verify `npm test` passes.

## 5. Expeditions, Territories & Dossier Views

- [ ] 5.1 Implement **Expeditions** (`web/src/features/expeditions/`): "Launch Expedition" control (all enabled companies or selected subset + `max_batch`), optional "Score Pending Flares" trigger (`POST /api/v1/expeditions/{id}/score`), live funnel telemetry card (`Fetched → Unseen → Territory → Pre-Filtered → Flares`, `salary_rejected`, and Stage-3 Green/Amber/Red counts), expedition run history with expandable per-company errors, and Company source health checks (`POST /api/v1/companies/check`) + enable/disable toggles (`PATCH /api/v1/companies/{id}`).
- [ ] 5.2 Implement **Territories & Comp Floors** (`web/src/features/territories/`): target region editor supporting add, edit, remove, reorder (`priority`), `CAD`/`USD` `min_base_salary` floors, location match/exclude pattern chips, state abbreviation, client-side validation, unsaved-changes indicator, and `PUT /api/v1/territories` persistence.
- [ ] 5.3 Implement **Dossier** (`web/src/features/dossier/`): `404` onboarding empty state, structured editor (`headline`, `summary`, `work_authorization`, `role_archetypes`, categorized `skills` / flattened `verified_skills`, `experience_highlights`, `verified_facts`, and `non_experience_guardrails` with `do_not_claim`/`do_not_ask_again`/`require_mandatory_context`), quick-add via `PATCH /api/v1/dossier`, full save via `PUT /api/v1/dossier`, and runtime YAML import (`POST /api/v1/dossier/import-yaml`) supporting client-side `.yaml`/`.yml` file reading, drag-and-drop, and pasted YAML with safe `422` error display.
- [ ] 5.4 Write Vitest component tests covering Expeditions launch/scoring/funnel/health checks, Territories comp floor editing/validation, and Dossier `404` onboarding, `PUT`/`PATCH` saves, and YAML import/`422` handling; verify `npm test` passes.

## 6. PWA Manifest, Icons & Offline Shell

- [ ] 6.1 Add geometric wing vector and raster PWA icons (`web/public/favicon.svg`, `web/public/icons/icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `apple-touch-icon-180.png`), configure `web/public/manifest.webmanifest` and Apple macOS Dock / iOS Home Screen meta tags in `web/index.html`, and configure `vite-plugin-pwa` (`generateSW`, `navigateFallback: '/index.html'`, `navigateFallbackDenylist: [/^\/api\//, /^\/health$/]`, `NetworkOnly` for `/api/*` and `/health`).
- [ ] 6.2 Verify `npm run build` outputs a valid `dist/manifest.webmanifest`, `dist/sw.js`, and all referenced icon assets with zero broken asset paths.

## 7. Playwright Mocked E2E Smoke Suite, Makefile & CI Integration

- [ ] 7.1 Implement Playwright E2E smoke tests (`web/e2e/smoke.spec.ts` + `web/playwright.config.ts`) running against `vite preview` with external network requests blocked and all `/health` and `/api/v1/**` routes fulfilled from OpenAPI-typed JSON fixtures, verifying Flare Feed tabs/filters/keyboard shortcuts, Expeditions launch + funnel + health checks, Territories comp floor saves, Dossier editing + YAML import, and PWA manifest/meta/offline shell behavior; verify `npm run test:e2e` passes offline.
- [ ] 7.2 Add `web-install`, `web-types-check`, `web-lint`, `web-test`, `web-e2e`, and `web-check` targets to `Makefile` and a `web-checks` job to `.github/workflows/ci.yml`, and verify both `make check` and `make web-check` pass end-to-end offline.
