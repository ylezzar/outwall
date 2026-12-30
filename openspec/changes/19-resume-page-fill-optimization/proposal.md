# Proposal

## Why

Tailored 1-page resumes frequently leave substantial unused whitespace at the bottom (for example, `1.24 in` / ~12.3% of usable body height—roughly 5–6 lines—on a real Linux Performance role) even when the candidate's Dossier still holds rich unused verified skills, role highlights, and `verified_facts`. Three compounding causes drive this underfill:

1. `_COMPACTION_LEVELS[0]` in `backend/src/outwall/tailoring/compiler.py` unconditionally caps `max_bullets_recent: 6` and `max_bullets_older: 3` on attempt 1, silently dropping valid LLM-drafted bullets even when they fit on 1 page and causing `tailor_sessions.tailored_content_json` to diverge from the rendered PDF.
2. `RESUME_DRAFT_SYSTEM_PROMPT` in `backend/src/outwall/tailoring/prompts.py` prescribes conservative caps (`3–4` skill categories, `4–6` recent bullets, `2–3` older bullets) without layout feedback, while `compile_one_page_resume()` is strictly one-way—it handles overflow (`> 1` page) via compaction but never measures underfill or triggers a grounded expansion pass.
3. `Dockerfile` builds on `python:3.12-slim` without installing sans-serif fonts, so Typst falls back from `Helvetica Neue` / `Arial` / `Liberation Sans` / `DejaVu Sans` to the narrower `New Computer Modern` serif font in Docker, accentuating vertical whitespace relative to local macOS rendering.

## What Changes

Introduce **19-resume-page-fill-optimization** — a cohesive backend + Docker slice that eliminates premature bullet truncation, measures real rendered PDF fill, runs a bounded strictly-grounded expansion pass when underfilled, keeps persisted session JSON aligned with the PDF, and normalizes Docker typography with zero breaking API or database schema changes:

- **Remove premature attempt-1 bullet truncation and add typography-first compaction:** restructure `_COMPACTION_LEVELS` in `backend/src/outwall/tailoring/compiler.py` into a 4-level ladder where attempts 1–2 preserve all LLM-drafted bullets (`None` caps) and only compact typography/margins before falling back to bullet trimming on heavier overflow. Return `rendered_content`, `page_fill_ratio`, and `remaining_pt` on `CompileResult`.
- **Deterministic PDF vertical fill measurement:** add `measure_page_fill()` using the existing `pypdf` dependency (combined CTM + text matrix baseline transform with descender allowance against active top/bottom margins) with zero extra subprocess calls or new dependencies.
- **Calibrated drafting prompt:** update `RESUME_DRAFT_SYSTEM_PROMPT` to target 92–97% 1-page US Letter fill using 3–5 relevant skill groups and full technical depth drawn from Dossier `experience_highlights` and `verified_facts`, letting the 1-page compiler handle tight overflow.
- **Bounded closed-loop underfill expansion pass:** add `tailor_max_compile_attempts: int = 4`, `tailor_target_min_fill_ratio: float = 0.90`, and `tailor_max_expansion_passes: int = 1` in `backend/src/outwall/config.py`. In `service.py` + `llm.py` + `prompts.py`, when attempt 1 compiles to 1 page below `tailor_target_min_fill_ratio`, `tailor_max_expansion_passes > 0`, and meaningful unused verified Dossier material exists, run at most `tailor_max_expansion_passes` grounded `expand_tailored_resume()` call supplying the current draft, exact remaining vertical space, and unused Dossier inventory. Pass the expanded draft through `enforce_tailored_guardrails()`, re-compile through the 1-page gate, and accept it only if it stays 1 page without bullet-dropping compaction and strictly increases `page_fill_ratio`; otherwise fall back cleanly to the baseline valid 1-page PDF.
- **Exact rendered-content persistence:** persist `final_compiled.rendered_content` to `tailor_sessions.tailored_content_json` so API responses always match what was rendered into the PDF.
- **Docker font parity:** install `fonts-liberation` in the `Dockerfile` runtime stage so Typst renders a consistent sans-serif font in Docker containers.

## In-Scope

- `backend/src/outwall/config.py` (`tailor_max_compile_attempts`, `tailor_target_min_fill_ratio`, `tailor_max_expansion_passes`).
- `backend/src/outwall/tailoring/compiler.py` (4-level compaction ladder with no-drop attempts 1–2, `max_attempts` compatibility, `measure_page_fill()`, enriched `CompileResult`).
- `backend/src/outwall/tailoring/prompts.py` (calibrated `RESUME_DRAFT_SYSTEM_PROMPT`, `RESUME_EXPAND_SYSTEM_PROMPT`, `compute_unused_dossier_inventory()`, `build_resume_expansion_prompt()`).
- `backend/src/outwall/tailoring/llm.py` (`TailorLlmClient.expand_tailored_resume()`).
- `backend/src/outwall/tailoring/service.py` (bounded underfill expansion loop, safe baseline fallback, persisting `rendered_content`).
- `Dockerfile` (install `fonts-liberation` in runtime image).
- Offline mocked-LLM + real Typst tests in `backend/tests/test_tailor_typst.py` and `backend/tests/test_tailor_engine.py` (and regression review of `backend/tests/test_tailor_api.py`), wired into `make check` and `.github/workflows/ci.yml`.

## Out-of-Scope

- Database schema changes, Alembic migrations, or OpenAPI/Web/Apple DTO changes (no breaking contract changes; surfacing fill-% telemetry badges in UI is deferred).
- Interactive WYSIWYG / inline resume bullet editing or manual "Expand / Refine" UI buttons in Web and Apple clients (deferred to a future slice).
- Changes to JD gap extraction, Dossier learning semantics, or `non_experience_guardrails` (`do_not_claim`) rules.
- Multi-page resume support (strict 1-page PDF gate remains mandatory).

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `resume-tailoring-studio`: stop truncating LLM-drafted bullets before overflow, enforce rendered-content persistence parity, add deterministic vertical page fill measurement with bounded grounded underfill expansion and safe baseline fallback, and extend the offline verification suite accordingly.

## Impact

- **Backend:** `backend/src/outwall/config.py`, `backend/src/outwall/tailoring/compiler.py`, `backend/src/outwall/tailoring/prompts.py`, `backend/src/outwall/tailoring/llm.py`, `backend/src/outwall/tailoring/service.py`, and `backend/tests/test_tailor_typst.py`, `backend/tests/test_tailor_engine.py`, `backend/tests/test_tailor_api.py`.
- **Deployment / Runtime:** `Dockerfile` runtime stage (`fonts-liberation` apt package).
- **APIs / Contracts / Clients:** zero breaking changes to `docs/openapi.json`, Web Scout HQ, or Apple SwiftUI clients.
- **Dependencies:** zero new Python, npm, or SwiftPM dependencies (reuses existing `pypdf` and `typst`).
