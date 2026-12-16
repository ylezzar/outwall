# Tasks

## 1. Schema, Config & Dependencies

- [ ] 1.1 Add `pypdf>=5.0.0` to `backend/pyproject.toml` and extend `Settings` (`backend/src/outwall/config.py`) with `tailor_output_dir` (default `data/resumes`), `typst_bin` (default `typst`), `tailor_max_questions` (default `5`), `tailor_max_compile_attempts` (default `3`), and local-only `resume_candidate_*` header settings (`full_name`, `email`, `phone`, `location`, `linkedin`, `github`, `website`); verify `pip install -e "backend[dev]"` succeeds.
- [ ] 1.2 Add `TailorSession` ORM model (`tailor_sessions` table with `user_id` FK and `job_id` FK) and `applied_tailor_session_id` FK column on `UserJobState` in `backend/src/outwall/models.py`, plus Pydantic v2 request/response schemas in `backend/src/outwall/schemas.py`.
- [ ] 1.3 Create Alembic migration `backend/alembic/versions/0003_tailor_sessions.py` (using `batch_alter_table` on `user_job_states` for SQLite/Postgres compatibility), extend `backend/tests/test_schema_and_seed.py` for upgrade/downgrade verification, and run `make migrate-check`.

## 2. Tailoring Core Logic — Gap Extraction, Guardrails & Dossier Learning

- [ ] 2.1 Implement `backend/src/outwall/tailoring/llm.py` and `prompts.py` reusing Outwall's multi-provider HTTP/retry pattern (`gemini`, `openai`, `anthropic`, `ollama`) with injectable `http_client` and `sleep_fn`, strict `GapExtractionPayload` / `TailoredResumePayload` schemas, and zero candidate contact PII sent to LLMs.
- [ ] 2.2 Implement `backend/src/outwall/tailoring/guardrails.py` with boundary-aware suppression of candidate gaps already present in the Dossier (`skills`, `verified_skills`, `experience_highlights`, `verified_facts`) or `non_experience_guardrails` (`do_not_ask_again` / `do_not_claim`), max-5 question truncation, and post-generation verification blocking `do_not_claim` / `none` / `adjacent` leaks and unverified numeric metrics on newly confirmed skills.
- [ ] 2.3 Implement `backend/src/outwall/tailoring/service.py` orchestrating session creation (auto-completing immediately if 0 gaps remain), `confirm` gap processing (`confirmed` + verbatim `save_to_dossier`, `adjacent` prep-only, `none` + `remember_non_experience` Dossier guardrail append), tailored content + `interview_prep` generation, and idempotent status transitions.

## 3. Typst Template, Compilation & 1-Page Gate

- [ ] 3.1 Create ATS-friendly single-column Typst template (`backend/src/outwall/tailoring/templates/resume.typ`) and safe Typst escaping (`escape_typst`) plus local-only candidate header injection and recruiter-clean filename sanitization (`<Name>_Resume.pdf`) in `backend/src/outwall/tailoring/compiler.py`.
- [ ] 3.2 Implement `typst compile` subprocess execution writing `.typ` and `.pdf` to gitignored `data/resumes/<session_id>/`, `pypdf` page-count verification, and the 3-attempt layout-compaction/bullet-trimming gate ensuring multi-page PDFs are never served.

## 4. REST API Endpoints & OpenAPI Contract

- [ ] 4.1 Implement `backend/src/outwall/api/routes_tailor.py` with `POST /api/v1/jobs/{job_id}/tailor/sessions`, `POST /api/v1/tailor/sessions/{session_id}/confirm`, `GET /api/v1/tailor/sessions/{session_id}`, `GET /api/v1/tailor/sessions/{session_id}/pdf` (`inline` or `?download=true` attachment with `<Name>_Resume.pdf`), and `GET /api/v1/jobs/{job_id}/tailor/sessions`, and register the router in `backend/src/outwall/main.py`.
- [ ] 4.2 Extend `backend/src/outwall/api/routes_jobs.py` and `backend/src/outwall/services/scoring.py` to expose user-scoped `tailored_resume_count` and `applied_tailor_session_id` on job list/detail responses and validate/persist `applied_tailor_session_id` in `PATCH /api/v1/jobs/{job_id}/status`; export updated `docs/openapi.json` via `make openapi`.

## 5. Backend Offline Fixture Tests & CI Typst Setup

- [ ] 5.1 Write `backend/tests/test_tailor_engine.py` verifying mocked-LLM gap extraction, Dossier & `non_experience` suppression (including `C++`/`TCP/IP`), max-5 cap, 0-gap auto-completion, `confirmed`/`adjacent`/`none` Dossier updates, and no-fabricated-metrics / forbidden-claim guardrails.
- [ ] 5.2 Write `backend/tests/test_tailor_typst.py` and `backend/tests/test_tailor_api.py` verifying real offline `typst compile` 1-page PDF output, `> 1` page compaction/trimming retry, irreducible overflow `409 Conflict`, PDF streaming headers (`<Name>_Resume.pdf`), version history ordering, `PATCH /status` session linking, and strict cross-user `404` isolation.
- [ ] 5.3 Update `.github/workflows/ci.yml` (`backend-checks`) to install Typst CLI (`typst-community/setup-typst`), confirm all new tests execute automatically under `make check` and CI, and run `make check` locally.

## 6. Web PWA Types, API Hooks & Flare Inspector Entry Point

- [ ] 6.1 Regenerate `web/src/api/generated.ts` via `make web-types`, add typed tailor client methods (`createTailorSession`, `confirmTailorSession`, `getTailorSession`, `listJobTailorSessions`, `getTailorPdfUrl`) in `web/src/api/client.ts` and `web/src/api/types.ts`, and add TanStack Query hooks + cache invalidation (`jobs`, `jobDetail`, `tailorSessions`, `dossier`) in `web/src/api/queries.ts`.
- [ ] 6.2 Update `JobInspector.tsx` and `JobListItem.tsx` to render the `"Tailor Resume"` button, tailored-resume count badge (`tailored_resume_count`), and `"Applied w/ Tailored"` indicator (`applied_tailor_session_id`).

## 7. Web PWA 3-Step Tailoring Drawer UI

- [ ] 7.1 Implement `web/src/features/tailor/TailorResumeDrawer.tsx` (`role="dialog"`, `Escape` close, shortcut suppression while open, existing-version launch vs. new tailoring pass) and `SkillCheckStep.tsx` (0–5 gap cards with `Yes, I have this` + 1-line detail + `Save to Dossier` toggle, `Adjacent (Prep only)` + note, and `No` + `Don't ask again` toggle).
- [ ] 7.2 Implement `GeneratingStep.tsx` (progress indicator + retry on error) and `ReviewApplyStep.tsx` (embedded PDF preview, recruiter-clean Download button, `Interview Talking Points` tab showing `matched_keywords` and `gap_talking_points`, version selector, and one-click `"Mark Applied"` linking `applied_tailor_session_id`).

## 8. Frontend Offline Tests, E2E Smoke & Final Verification

- [ ] 8.1 Add OpenAPI-typed tailor fixtures to `web/src/test/fixtures.ts`, write Vitest unit/component tests (`web/src/features/tailor/TailorResumeDrawer.test.tsx`, `JobInspector` badge tests, shortcut suppression inside dialog), and extend `web/e2e/smoke.spec.ts` with mocked E2E verification of the full 3-step Tailoring Studio flow.
- [ ] 8.2 Run `make check` and `make web-check` locally to verify all backend, OpenAPI/TypeScript drift, ESLint, Vitest, PWA build, and Playwright E2E checks pass cleanly, then perform a manual UI smoke test against a real Green Flare job before archiving.
