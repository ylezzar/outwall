# Design

## Context

See [proposal.md](./proposal.md) for motivation and scope, and `specs/` for behavioral requirements.

Slices 1–3 established the FastAPI backend, `Dossier` storage with PII stripping, multi-provider LLM client patterns (`gemini`, `openai`, `anthropic`, `ollama`), deterministic token/boundary matching (`_compile_positive_pattern`), `UserJobState` triage persistence, and the React/TypeScript/Tailwind Scout HQ Web PWA (`web/`). Slice 4 (`04-resume-tailoring-studio`) extends both the backend and `web/` to extract up to 5 real JD gaps against the Dossier, learn answers back into the Dossier, draft strictly grounded resume content, compile a 1-page PDF via Typst (`typst compile`), and surface the 3-step Tailoring Studio in the Flare Feed Inspector.

## Goals / Non-Goals

**Goals:**
- Keep `tailor_sessions` and linked application state strictly user-scoped (`user_id` FK) on top of the Shared Ingestion `jobs` catalog.
- Guarantee zero fabricated skills, employers, titles, dates, credentials, or numeric metrics on generated resumes through deterministic pre-filtering and post-generation verification.
- Keep candidate contact PII (name, email, phone, location, profile URLs) strictly local—injected at Typst render time, never stored in `dossiers`, and never sent to external LLM providers.
- Enforce a hard 1-page PDF invariant using real `typst compile` + `pypdf` page inspection with bounded layout compaction and bullet trimming.
- Reuse Outwall's existing multi-provider LLM HTTP/retry pattern and OpenAPI-driven TypeScript generation so offline CI tests stay fast and 100% deterministic.

**Non-Goals:**
- Asynchronous job queues or background worker processes (Slice 5 `05-scheduled-expeditions`); Slice 4 tailoring sessions run synchronously with clear client progress and retry controls.
- Multi-template visual editing, cover letters, DOCX output, or multi-page resumes.
- Persisting tailored PDFs into browser storage (`localStorage`/`IndexedDB`/SW cache) or git; PDFs live strictly on the backend under gitignored `data/resumes/<session_id>/`.

## Decisions

### 1. Shared Ingestion vs. User-Scoped Data Boundary
The relational schema preserves Outwall's clean separation between shared catalog data and per-user data:

- **Shared Ingestion Tables (unchanged):** `companies`, `jobs`, `expeditions`. Multiple users can tailor resumes against the same `jobs.id` without duplicating job postings.
- **User-Scoped Tables:** `users`, `territories`, `dossiers`, `user_job_states`, and **new `tailor_sessions`**:
  - `tailor_sessions` carries both `user_id` (`ForeignKey("users.id", ondelete="CASCADE")`, indexed) and `job_id` (`ForeignKey("jobs.id", ondelete="CASCADE")`, indexed).
  - Every `GET`, `POST .../confirm`, and `GET .../pdf` endpoint filters by `TailorSession.user_id == current_user_id`, returning `404 Not Found` for cross-user IDs.
  - `user_job_states` adds `applied_tailor_session_id` (`String(36)`, `ForeignKey("tailor_sessions.id", ondelete="SET NULL")`, nullable) so each user's application record links to the exact tailored resume version used.

### 2. Database Schema & Alembic Migration (`0003_tailor_sessions`)
- **New table `tailor_sessions`:**
  - `id`: `String(36)` PK (UUID string)
  - `user_id`: `String(128)` FK -> `users.id` (`ON DELETE CASCADE`), indexed
  - `job_id`: `String(36)` FK -> `jobs.id` (`ON DELETE CASCADE`), indexed
  - `status`: `String(32)` (`"awaiting_gap_answers"` | `"generating"` | `"completed"` | `"failed"`)
  - `provider`: `String(32)` (e.g., `"gemini"`, `"openai"`, `"anthropic"`, `"ollama"`)
  - `model`: `String(128)`
  - `gap_questions_json`: `JSON` (`list[dict]`, max 5 items: `id`, `skill`, `importance`, `jd_context`, `question`)
  - `gap_answers_json`: `JSON` (`list[dict]`: `question_id`, `skill`, `status`, `user_context`, `save_to_dossier`, `remember_non_experience`)
  - `tailored_content_json`: `JSON` (`dict | None`: structured `headline`, `summary`, `skill_groups`, `experience_sections`, `education_lines`)
  - `interview_prep_json`: `JSON` (`dict | None`: `matched_keywords`, `gap_talking_points`)
  - `pdf_path`: `Text | None` (relative path under `data/resumes/<session_id>/resume.pdf`)
  - `typst_path`: `Text | None` (relative path under `data/resumes/<session_id>/resume.typ`)
  - `pdf_filename`: `String(255) | None` (recruiter-clean `<Name>_Resume.pdf`)
  - `page_count`: `Integer | None`
  - `compile_attempts`: `Integer` (`default=0`)
  - `error_message`: `Text | None`
  - `created_at`, `updated_at`: `DateTime(timezone=True)`
- **`user_job_states` alteration:**
  - Add `applied_tailor_session_id` (`String(36)`, nullable) using Alembic `batch_alter_table("user_job_states")` so SQLite and Postgres upgrade/downgrade cycles succeed cleanly.
- **Computed job metadata:** `tailored_resume_count` on `JobSummaryResponse` / `JobDetailResponse` is computed via a user-scoped count subquery (`status == "completed"` or total completed sessions for `(user_id, job_id)`), avoiding denormalized counter drift.

### 3. LLM Orchestration & Structured Output Design
- **Decision:** Introduce `backend/src/outwall/tailoring/llm.py` sharing the HTTP transport, auth/429/5xx error classification, retry/backoff configuration (`Settings.scoring_*`), and `app.state.llm_http_client` / `app.state.sleep_fn` injection hooks used by `scoring/providers.py`.
- **Two Strict Pydantic v2 Schemas:**
  1. `GapExtractionPayload`: `gaps: list[ExtractedGapItem]` (LLM asked for top 8 candidate gaps ordered by impact so after deterministic suppression of already-known/guardrail skills we still have up to 5 genuine gaps; truncated deterministically to `max_questions=5`).
  2. `TailoredResumePayload`:
     - `headline: str`
     - `summary: str`
     - `skill_groups: list[TailoredSkillGroup]` (`category`, `items`)
     - `experience_sections: list[TailoredExperienceSection]` (`organization`, `role`, `period`, `bullets: list[str]`)
     - `education_lines: list[str]` (only populated from verified Dossier facts/local config when present)
     - `matched_keywords: list[str]`
     - `gap_talking_points: list[GapTalkingPoint]` (`skill`, `disposition`, `talking_point`)
- **Provider Support:** Supports `gemini`, `openai`, `anthropic`, and `ollama`. Requesting `manual_batch` or invoking automated tailoring without a configured Dossier or non-empty `job.description_text` returns `400 Bad Request` with an explicit message.
- **Alternative Considered:** Using `manual_batch` for resume tailoring. Rejected because interactive gap extraction and per-job bullet tailoring require synchronous structured drafting in the studio workflow (though tests mock the LLM HTTP responses identically to Slice 2).

### 4. Deterministic Gap Suppression & Truthfulness Guardrails
- **Gap Suppression (`backend/src/outwall/tailoring/guardrails.py`):**
  - Collect all normalized Dossier terms from `skills_json`, `verified_skills_json`, `experience_highlights_json` (`role`, `technologies`, `highlights`), and `verified_facts_json` (`statement`, `tags`), plus all `non_experience_guardrails_json` entries where `do_not_ask_again` or `do_not_claim` is `True` (checking both `skill` and `keywords`).
  - Match each LLM-proposed gap skill and extracted term using boundary-aware patterns (`_compile_positive_pattern` from `outwall.filtering.keywords`) so special-symbol terms (`C++`, `TCP/IP`, `CI/CD`) match accurately without substring false positives (`C` matching `CI/CD`).
  - Deduplicate remaining gaps case-insensitively and truncate to `5`. If `len(gaps) == 0`, immediately proceed to generation (`status = "completed"`) in the `POST /api/v1/jobs/{job_id}/tailor/sessions` call.
- **Dossier Learning (`POST /api/v1/tailor/sessions/{session_id}/confirm`):**
  - `confirmed` + `save_to_dossier=True`: Uses `append_to_dossier()` to add the skill under a `"Confirmed Skills"` category (merging into `verified_skills_json`) and, if `user_context` is non-empty, appends a `VerifiedFact(category="confirmed_skill", statement=f"{skill}: {user_context}", source="tailor_studio")` verbatim—never rewriting or adding numbers.
  - `adjacent`: Never written to Dossier skills or resume content; injected into the generation prompt strictly under an `adjacent_for_interview_prep_only` section so `gap_talking_points` covers how to bridge it honestly.
  - `none` + `remember_non_experience=True`: Appends `NonExperienceGuardrail(skill=skill, keywords=[skill], reason="Marked as non-experience in Tailoring Studio", do_not_claim=True, do_not_ask_again=True)` via `append_to_dossier()`.
- **Post-Generation Guardrail Verification:**
  - **Forbidden-Term Check:** Scan `headline`, `summary`, `skill_groups`, and `experience_sections` using boundary-aware patterns for every Dossier `do_not_claim` guardrail, every `"none"` answer, and every `"adjacent"`-only skill. Strip/remove any violating skill item or bullet (or fail with `422`/error if the core output cannot be sanitized truthfully).
  - **No-Fabricated-Metrics Check:** Extract numeric/percentage/scale tokens (`\d+%`, `\$\d+`, `\d+x`, `\d+\+?`) from every `confirmed` answer that had **no** numeric tokens in `user_context` and no matching numbers in the Dossier. Verify any generated bullet or summary sentence mentioning that newly confirmed skill does not introduce ungrounded numeric metrics; if detected, strip the unverified metric phrase or regenerate/replace with the verbatim user-confirmed phrasing.

### 5. Local-Only Candidate Header & PII Separation
- **Decision:** Candidate contact details (`full_name`, `email`, `phone`, `location`, `linkedin`, `github`, `website`) are configured via `.env` (`OUTWALL_RESUME_CANDIDATE_*` settings in `config.py`) or passed as an optional transient `candidate_header` override in the tailor request, and injected **exclusively** into the local Typst `.typ` file at PDF compile time.
- **Why:** Preserves Slice 2's strict invariant that `dossiers` never persist personal contact PII and external LLM APIs never receive candidate name, email, phone, or address.
- **Recruiter-Clean Filename:** `build_pdf_filename(full_name)` converts `"Yacine Lezzar"` -> `"Yacine_Lezzar_Resume.pdf"` (sanitizing non-alphanumeric characters cleanly, falling back to `"Candidate_Resume.pdf"` if no name is configured).

### 6. Typst Template, Escaping, and Strict 1-Page Gate
- **Decision:** Render a clean, single-column, ATS-parseable Typst template (`backend/src/outwall/tailoring/templates/resume.typ`) via Python string/template rendering with dedicated Typst escaping (`escape_typst(text)` escaping `\`, `#`, `$`, `*`, `_`, `[`, `]`, `<`, `>`, `@`, `` ` ``) so arbitrary JD/user text can never inject Typst markup or break compilation.
- **Local Storage:** Write `.typ` and `.pdf` artifacts to `<settings.tailor_output_dir>/<session_id>/` (default `data/resumes/<session_id>/`, resolved safely with `session_id` UUID validation so path traversal is impossible). `data/` is already in `.gitignore`.
- **1-Page Gate & Compaction Ladder:**
  1. **Attempt 1 (Standard):** `10pt` body font, `0.5in` margins, up to 4 bullets per role.
  2. **Attempt 2 (Compact):** `9.5pt` body font, `0.42in` margins, tighter section spacing, trim lowest-priority bullets (cap 3 bullets per older role).
  3. **Attempt 3 (Tight):** `9.0pt` body font, `0.38in` margins, concise 2-line summary, cap 2–3 bullets per role.
  - After each `typst compile` subprocess call (`timeout=15s`), inspect page count using `pypdf.PdfReader(pdf_path).pages`. Stop as soon as `len(pages) == 1`. If `len(pages) > 1` after Attempt 3, remove/do not expose the multi-page PDF as downloadable, mark `session.status = "failed"` with an explicit page-overflow error message, and return `409 Conflict` from `/pdf`—guaranteeing a >1-page PDF is never served.
- **Alternative Considered:** LaTeX (`pdflatex`/`tectonic`) or WeasyPrint HTML-to-PDF. Rejected because Typst (`0.15.x`) compiles in ~50–150ms as a single lightweight static binary, has deterministic layout/margins, and installs cleanly on macOS (`brew install typst`) and GitHub Actions (`typst-community/setup-typst`).

### 7. Frontend Architecture (`web/src/features/tailor/`)
- **OpenAPI Contract Sync:** Regenerate `web/src/api/generated.ts` via `npm run gen:types` after exporting `docs/openapi.json`. All new client methods and TanStack Query hooks (`useJobTailorSessions`, `useTailorSession`, `useCreateTailorSession`, `useConfirmTailorSession`) use generated schema types.
- **UI Entry Point (`JobInspector.tsx` & `JobListItem.tsx`):**
  - `JobInspector` action bar adds a `"Tailor Resume"` button (with count badge if `job.tailored_resume_count > 0`, and `"Applied w/ Tailored"` indicator if `job.applied_tailor_session_id` is set).
  - `JobListItem` displays a subtle tailored icon/count pill when `job.tailored_resume_count > 0`.
- **Three-Step Drawer (`TailorResumeDrawer.tsx`):**
  - Rendered with `role="dialog"` and `aria-modal="true"` so `useTriageShortcuts` automatically suppresses `j`/`k`/`s`/`a`/`x`/`o`/`/` shortcuts while open (and `Escape` closes the drawer).
  - **Opening behavior:** If completed sessions already exist for `job.id`, opens on Step 3 (`Review & Apply`) showing the latest version with a `"New Tailored Version"` button; otherwise calls `POST /api/v1/jobs/{job_id}/tailor/sessions`.
  - **Step 1 (`SkillCheckStep.tsx`):** Compact cards for the 0–5 gaps with three mutually exclusive disposition pills (`Yes, I have this`, `Adjacent (Prep only)`, `No`), conditional 1-line input + `Save to Dossier` toggle for `Yes`, optional note for `Adjacent`, and `Don't ask again` toggle for `No`.
  - **Step 2 (`GeneratingStep.tsx`):** Clean progress indicator while `POST /api/v1/tailor/sessions/{id}/confirm` executes, with retry button on error.
  - **Step 3 (`ReviewApplyStep.tsx`):**
    - Sub-tabs: `Resume Preview` (embedded `<iframe src={pdfUrl}>` / fallback link to `/api/v1/tailor/sessions/{id}/pdf`) and `Interview Talking Points` (`matched_keywords` badges + `gap_talking_points` cards).
    - Header controls: version dropdown (`v1`, `v2`, …), recruiter-clean `<a download>` button (`GET /api/v1/tailor/sessions/{id}/pdf?download=true`), and one-click `"Mark Applied"` button (`PATCH /api/v1/jobs/{id}/status` with `triage_status: "applied"` and `applied_tailor_session_id: session.id`).
    - On `confirm` or `"Mark Applied"` success, invalidate `["jobs"]`, `["job", jobId]`, `["tailorSessions", jobId]`, and `["dossier"]` queries so UI state stays synchronized immediately.
- **PWA Safety:** `/api/v1/tailor/**` paths fall under the existing Workbox `NetworkOnly` `/api/.*` rule and `navigateFallbackDenylist` so private tailored resumes and PDFs never enter browser Cache Storage.

### 8. Failure Modes & Idempotency Guarantees
- **Missing `typst` binary or compile error:** Caught cleanly in compiler service; session transitions to `"failed"` with actionable `error_message`, returning a structured HTTP `500`/`502` or error payload without crashing the API process.
- **Duplicate confirm clicks:** `POST /api/v1/tailor/sessions/{id}/confirm` checks `session.status`: if already `"completed"`, returns the existing completed session idempotently (unless `force_regenerate` is explicitly requested, or returns `409` if currently `"generating"`). Frontend also disables submit while `isPending`.
- **LLM transient failure / invalid JSON:** Retried using `Settings.scoring_max_retries` + exponential backoff; on failure after retries, session persists `"failed"` with `error_message` so user can retry without losing their gap answers.
- **Missing PDF file on disk:** `GET /api/v1/tailor/sessions/{id}/pdf` checks both `session.status == "completed"` and `pdf_path.exists()`, returning `409 Conflict` or `404 Not Found` cleanly.

## Risks / Trade-offs

- **Typst CLI runtime dependency in backend containers and CI:** `typst` is an external binary rather than a pure-Python wheel. → **Mitigation:** Install Typst in `.github/workflows/ci.yml` (`typst-community/setup-typst`), surface clear startup/compile error if `typst` is missing locally, and configure `OUTWALL_TYPST_BIN` for custom paths.
- **Strict 1-page fitting on very dense Dossiers:** An LLM draft with verbose bullets could exceed 1 page even after moderate margin tightening. → **Mitigation:** Bound prompt bullet counts per role, run the 3-level deterministic compaction/bullet-trimming ladder, and verify `len(pages) == 1` with `pypdf` before marking `completed`.
- **Browser PDF `<iframe>` rendering in headless Playwright or mobile Safari:** Mobile iOS PWAs and headless Chromium sometimes prompt download instead of inline iframe rendering depending on headers/plugins. → **Mitigation:** Serve `Content-Disposition: inline` on `/pdf`, provide an explicit recruiter-clean `Download` button (`?download=true`) alongside the preview, and validate `/pdf` response bytes + preview element cleanly in Playwright.

## Migration / Rollout Plan

1. Add `pypdf` to `backend/pyproject.toml`, create `TailorSession` + `UserJobState.applied_tailor_session_id` + Alembic migration `0003_tailor_sessions.py`, and verify `make migrate-check`.
2. Implement `backend/src/outwall/tailoring/` (gap extraction, suppression, Dossier learning, guardrail verifier, Typst template + 1-page gate) and `routes_tailor.py` + `routes_jobs.py` delta, then export `docs/openapi.json`.
3. Add Typst setup to `.github/workflows/ci.yml`, write offline backend tests (`test_tailor_engine.py`, `test_tailor_typst.py`, `test_tailor_api.py`), and verify `make check`.
4. Regenerate `web/src/api/generated.ts`, build `TailorResumeDrawer` + `JobInspector` integration, add Vitest + Playwright offline smoke tests, and verify `make web-check`.
