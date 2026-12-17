# Proposal

## Why

Slices 1–3 deliver automated job ingestion, regional salary-parity filtering, Dossier-grounded Flare scoring (`why_fit`, `main_gap`, `resume_angle`), and the Scout HQ Web PWA for triage. However, when a candidate decides to apply for a high-signal Green or Amber Flare role, they still have to manually audit JD skill gaps against their Dossier, remember which gaps they genuinely have versus lack, and hand-craft a 1-page tailored resume and interview prep sheet outside the app. Introducing **Slice 4 (`04-resume-tailoring-studio`)** closes that loop with a fast, strictly truthful, Dossier-grounded 1-page resume tailoring studio inside Outwall.

## What Changes

Introduce **Slice 4 (`04-resume-tailoring-studio`)** — an end-to-end, truthful 1-page resume tailoring and interview-prep workflow spanning a user-scoped backend tailoring engine, Typst PDF compilation pipeline, and a 3-step Tailoring Studio drawer in Scout HQ (`web/`).

**In Scope:**
- **User-Scoped `tailor_sessions` Persistence & API (`backend/`):**
  - Add `tailor_sessions` table (`user_id` FK, `job_id` FK) via Alembic migration `0003_tailor_sessions`, plus `applied_tailor_session_id` FK on `user_job_states`.
  - `POST /api/v1/jobs/{job_id}/tailor/sessions`: Compares the job's full description (`description_text`) against the user's Dossier (`skills`, `verified_skills`, `experience_highlights`, `verified_facts`, and `non_experience_guardrails`) using the configured LLM provider, deterministically suppresses skills already known in the Dossier or marked `non_experience`, and extracts at most **5** high-impact missing skills/experiences. Returns `status: "awaiting_gap_answers"` with the question list, or skips directly to generation (`status: "completed"`) when 0 gaps remain.
  - `POST /api/v1/tailor/sessions/{session_id}/confirm`: Accepts structured gap answers:
    - `confirmed` (+ optional 1-line `user_context` + `save_to_dossier: bool`): permitted on this tailored resume; if `save_to_dossier=true`, appends the skill and verbatim user context to the user's Dossier without inventing metrics beyond what the user supplied.
    - `adjacent` (+ optional note): added only to interview prep talking points, **never** claimed as primary experience on the compiled PDF.
    - `none` (+ `remember_non_experience: bool`): excluded from the resume; if `remember_non_experience=true`, appends a `NonExperienceGuardrail` (`do_not_claim=True`, `do_not_ask_again=True`) to the user's Dossier so future tailoring runs suppress it automatically.
  - **Truthful Content Generation & 1-Page Typst PDF Compilation:** Generates structured resume sections strictly obeying all Dossier guardrails and gap answers (never fabricating metrics on newly confirmed skills), injects a local-only candidate contact header (from `.env` settings or optional per-session override—never sent to LLM providers or stored as Dossier PII), compiles a strictly 1-page ATS-friendly PDF via `typst compile` stored under gitignored `data/resumes/<session_id>/`, enforces a 1-page PDF gate (compacts/trims and retries if `> 1` page), and generates `interview_prep` (`matched_keywords`, `gap_talking_points`).
  - `GET /api/v1/tailor/sessions/{session_id}`: Returns session metadata, status, gap Q&A, tailored resume payload, `interview_prep` notes, page count, and recruiter-clean PDF filename.
  - `GET /api/v1/tailor/sessions/{session_id}/pdf`: Streams the compiled PDF with `Content-Disposition` using a recruiter-clean `<Name>_Resume.pdf` filename (`inline` for embedded preview or `attachment` when `?download=true`).
  - `GET /api/v1/jobs/{job_id}/tailor/sessions`: Lists tailored resume version history for the job and active user.
- **Additive `expedition-api` Extensions:**
  - Include `tailored_resume_count` and `applied_tailor_session_id` on `JobSummaryResponse` / `JobDetailResponse`.
  - Allow `PATCH /api/v1/jobs/{job_id}/status` to accept optional `applied_tailor_session_id` so marking a job applied links directly to the tailored resume session used.
- **Scout HQ Web PWA Tailoring Studio (`web/`):**
  - Add a `"Tailor Resume"` action button and tailored-resume count badge in the Flare Feed Inspector (`JobInspector`), plus a compact tailored indicator on job list items when sessions exist.
  - Clicking `"Tailor Resume"` opens a 3-step `TailorResumeDrawer` (`role="dialog"`):
    1. **Skill Check (App-Only):** Fast cards for the 0–5 JD gaps (`Yes, I have this` + 1-line detail + `Save to Dossier` toggle / `Adjacent (Prep only)` + optional note / `No` + `Don't ask again` toggle).
    2. **Generating:** Progress indicator while drafting tailored content and compiling the 1-page Typst PDF (with retry on failure).
    3. **Review & Apply:** Embedded PDF preview, recruiter-clean Download button (`<Name>_Resume.pdf`), `Interview Talking Points` tab (`matched_keywords` + `gap_talking_points`), version history switcher, and one-click `"Mark Applied"` button linking this tailored resume to the job's application record.
- **Offline Tests & CI Coverage:**
  - Backend pytest tests mocking all LLM HTTP calls and verifying deterministic gap suppression, Dossier learning updates, no-fabricated-metrics guardrails, user isolation, and real offline `typst compile` 1-page PDF verification (including `> 1` page compaction/retry).
  - Typst CLI installation in `.github/workflows/ci.yml` (`backend-checks`), refreshed `docs/openapi.json` + `web/src/api/generated.ts`, and offline Vitest + Playwright E2E tests for the 3-step Tailoring Studio flow.

**Out of Scope (deferred to Slices 5–6 or later):**
- Recurring background expedition scheduler, worker queues, and daily digest notifications (`05-scheduled-expeditions`).
- Native macOS and iOS SwiftUI client (`06-apple-native-swiftui`).
- Visual multi-template resume designer, cover letter generation, DOCX export, or multi-page CV layouts (Slice 4 compiles a single ATS-clean, strictly 1-page Typst PDF template).
- Storing personal contact PII inside `dossiers` or transmitting candidate contact PII to external LLM providers.

## Capabilities

### New Capabilities
- `resume-tailoring-studio`: End-to-end, user-scoped job gap extraction (max 5 gaps with Dossier/guardrail suppression), truthful confirmation and Dossier learning, no-fabrication resume drafting, strict 1-page Typst PDF compilation and streaming, and interview prep generation.

### Modified Capabilities
- `expedition-api`: Expose `tailored_resume_count` and `applied_tailor_session_id` on job payloads and support linking `applied_tailor_session_id` via `PATCH /api/v1/jobs/{id}/status`.
- `scout-hq-web-app`: Add the Flare Inspector `"Tailor Resume"` entry point/badge and the 3-step Tailoring Studio drawer (`Skill Check`, `Generating`, `Review & Apply` with PDF preview, download, talking points, and one-click `"Mark Applied"`).

## Impact

- **Database & Migrations:** New `tailor_sessions` table and `user_job_states.applied_tailor_session_id` column via `backend/alembic/versions/0003_tailor_sessions.py`.
- **Backend Code & Dependencies:** New `backend/src/outwall/tailoring/` package (schemas, LLM orchestrator, gap suppressor, guardrail verifier, Typst compiler + template), `backend/src/outwall/api/routes_tailor.py`, updates to `routes_jobs.py`, `models.py`, `schemas.py`, `config.py`, `main.py`, plus `pypdf` dependency in `backend/pyproject.toml` and local gitignored `data/resumes/<session_id>/` storage.
- **OpenAPI & Frontend (`web/`):** Refreshed `docs/openapi.json` and `web/src/api/generated.ts`; new `web/src/features/tailor/` components, TanStack Query hooks, `JobInspector`/`JobListItem` badges, and Vitest + Playwright smoke tests.
- **CI & Tooling:** `.github/workflows/ci.yml` installs Typst CLI in `backend-checks` so offline `typst compile` tests run in CI under `make check`.
