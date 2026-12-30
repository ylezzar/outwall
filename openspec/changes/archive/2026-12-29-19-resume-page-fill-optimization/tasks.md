# Tasks

## 1. Configuration

- [x] 1.1 Update `backend/src/outwall/config.py` to set `tailor_max_compile_attempts: int = 4`, and add `tailor_target_min_fill_ratio: float = 0.90` and `tailor_max_expansion_passes: int = 1` (with sensible bounds validation if appropriate).
- [x] 1.2 Document optional `OUTWALL_TAILOR_TARGET_MIN_FILL_RATIO` and `OUTWALL_TAILOR_MAX_EXPANSION_PASSES` defaults in `.env.example` (if desired alongside existing tailoring config).

## 2. Compiler Ladder & Fill Measurement

- [x] 2.1 Replace `_COMPACTION_LEVELS` in `backend/src/outwall/tailoring/compiler.py` with the 4-level typography-first ladder (levels 0–1 with `None` bullet caps, levels 2–3 with `6/3` and `4/2` bullet caps) and add level-selection logic so `max_attempts < 4` always includes level `0` and level `-1` (preserving `max_attempts=3` compatibility).
- [x] 2.2 Implement `measure_page_fill()` in `backend/src/outwall/tailoring/compiler.py` using `pypdf` CTM + text matrix baseline transform (`y = cm[1]*tm[4] + cm[3]*tm[5] + cm[5]`), `0.25 * font_pt` descender allowance, active top/bottom margins, and `[0.0, 1.0]` clamping (returning `(0.0, usable_pt)` for empty text).
- [x] 2.3 Extend `CompileResult` with `rendered_content: TailoredResumeContent`, `page_fill_ratio: float`, `remaining_pt: float`, and `dropped_bullets: bool`, and populate them on every successful 1-page compile in `compile_one_page_resume()`.

## 3. Prompts, Unused Inventory & Expansion LLM Client

- [x] 3.1 Calibrate `RESUME_DRAFT_SYSTEM_PROMPT` in `backend/src/outwall/tailoring/prompts.py` to target 92–97% 1-page US Letter fill using 3–5 relevant skill groups and full technical depth from Dossier `experience_highlights` and `verified_facts`.
- [x] 3.2 Implement `compute_unused_dossier_inventory()` and `has_unused_dossier_material()` in `backend/src/outwall/tailoring/prompts.py`, excluding `non_experience_guardrails` (`do_not_claim`) and `"none"`/`"adjacent"` gap answers and checking skill match + normalized token overlap for highlights and `verified_facts`.
- [x] 3.3 Add `RESUME_EXPAND_SYSTEM_PROMPT` and `build_resume_expansion_prompt()` in `backend/src/outwall/tailoring/prompts.py` supplying the sanitized Dossier (zero PII), gap confirmations, job posting, baseline rendered content, exact remaining vertical space (`remaining_pt`, `remaining_in`, approximate lines), and unused Dossier inventory.
- [x] 3.4 Add `TailorLlmClient.expand_tailored_resume()` in `backend/src/outwall/tailoring/llm.py` reusing `_invoke_with_retries()`, `tailored_resume_json_schema()`, and `TailoredResumePayload`.

## 4. Service Expansion Loop & Safe Fallback

- [x] 4.1 Update `_generate_and_compile()` in `backend/src/outwall/tailoring/service.py` to snapshot baseline artifacts (`resume.pdf`, `resume.typ`, `resume_data.json`), run at most `settings.tailor_max_expansion_passes` expansion pass when `page_count == 1`, `not dropped_bullets`, `page_fill_ratio < settings.tailor_target_min_fill_ratio`, and `has_unused_dossier_material(inventory)` is `True`.
- [x] 4.2 Enforce `enforce_tailored_guardrails()` on every expanded draft before compiling, accept only when `page_count == 1`, `not dropped_bullets`, and `page_fill_ratio > final_compiled.page_fill_ratio`, restore the baseline artifact snapshot atomically on any rejection or exception, and persist `final_compiled.rendered_content` to `tailor_sessions.tailored_content_json` and `total_attempts` to `tailor_sessions.compile_attempts`.

## 5. Docker Font Parity

- [x] 5.1 Add `fonts-liberation` to the runtime `apt-get install` block in `Dockerfile` so Typst renders consistent sans-serif typography inside Docker containers.

## 6. Offline Tests & CI Verification

- [x] 6.1 Add offline real-Typst tests in `backend/tests/test_tailor_typst.py` verifying: attempt 1 preserves `> 6` recent bullets / `> 3` older bullets when they fit on 1 page and returns matching `rendered_content`; slight overflow compacts typography before dropping bullets (`compile_attempts == 2`, `dropped_bullets is False`); heavy overflow trims bullets within both `max_attempts=3` and `max_attempts=4`; `measure_page_fill()` ranks sparse vs. dense 1-page PDFs accurately within geometry bounds.
- [x] 6.2 Add offline mocked-LLM + real-Typst tests in `backend/tests/test_tailor_engine.py` verifying: underfilled baseline with unused Dossier material triggers exactly 1 expansion pass, increases `page_fill_ratio`, and persists expanded `rendered_content`; expansion draft introducing `do_not_claim`/`adjacent`/`none` items or fabricated metrics is sanitized before compiling; expansion LLM errors, non-improving fill, or bullet-dropping overflow restore the baseline 1-page PDF with `status == "completed"`; sparse Dossier or `tailor_max_expansion_passes=0` skips the expansion LLM call; and review `backend/tests/test_tailor_engine.py` and `backend/tests/test_tailor_api.py` fixtures so fixed-count LLM mocks stay deterministic.
- [x] 6.3 Confirm all new tests are covered automatically by `.github/workflows/ci.yml` and `Makefile`, and run `make check` locally (ruff, offline pytest, Alembic migration check, OpenAPI drift check) to confirm everything passes with zero live network calls.
