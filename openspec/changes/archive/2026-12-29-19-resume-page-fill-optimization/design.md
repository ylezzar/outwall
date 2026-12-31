# Design

## Context

See `proposal.md` for motivation and scope boundaries, and `specs/resume-tailoring-studio/spec.md` for behavioral requirements.

Currently, the resume tailoring pipeline runs:
`TailorLlmClient.draft_tailored_resume()` -> `enforce_tailored_guardrails()` -> `compile_one_page_resume()` -> persist `tailored_content_json` and artifact paths on `TailorSession`.

Three constraints shape the design:
- **Zero schema or API contract changes:** `docs/openapi.json`, `web/`, and `apple/` remain untouched; no Alembic migration is needed.
- **Zero new dependencies:** `pypdf` and `typst` are already installed in both local dev, Docker, and CI.
- **Strict truthfulness:** expanded drafts must obey the exact same `enforce_tailored_guardrails()` rules (`do_not_claim`, `none`, `adjacent`, role/org/period locking, deterministic education/publications, and no fabricated metrics).

## Goals / Non-Goals

**Goals:**
- Never drop LLM-drafted bullets on attempt 1 when they fit on 1 page; compact typography before trimming bullets on slight overflow.
- Measure real rendered vertical fill deterministically on every 1-page compile using `pypdf`.
- Run at most one bounded, strictly-grounded LLM expansion pass when a baseline 1-page resume is underfilled and unused verified Dossier material exists, with guaranteed fallback to the valid baseline 1-page PDF.
- Guarantee `tailor_sessions.tailored_content_json` matches the exact content rendered into the compiled PDF.
- Eliminate Docker serif fallback (`New Computer Modern`) by installing `fonts-liberation` in the runtime image.

**Non-Goals:**
- Adding DB columns or surfacing fill percentage / manual "Expand" controls in Web or Apple UIs.
- Interactive bullet editing or multi-page resume output.
- Replacing `pypdf` or changing Typst template structure beyond what already reads `resume_data.json`.

## Decisions

### 1. Data Model Placement: Shared Ingestion vs. User-Scoped Tables

- **Shared Ingestion tables (unchanged):** `companies`, `jobs`, `expeditions` — no changes.
- **User-Scoped tables (`user_id` FK — schema unchanged):**
  - `dossiers`, `territories`, `user_job_states`, `scoring_queue_items`, `scoring_worker_state`, `user_schedules`: untouched.
  - `tailor_sessions`: no DDL changes. One behavioral invariant is tightened: `tailored_content_json` MUST store `final_compiled.rendered_content` (the exact post-compaction payload fed into Typst) rather than the pre-compaction guarded draft.

### 2. Configuration Knobs (`backend/src/outwall/config.py`)

Add/update three runtime settings (all env-overridable via `OUTWALL_` prefix):
- `tailor_max_compile_attempts: int = 4` (raised from `3` to cover the 4-level compaction ladder below).
- `tailor_target_min_fill_ratio: float = 0.90` (baseline 1-page PDFs strictly below `0.90` are eligible for expansion).
- `tailor_max_expansion_passes: int = 1` (hard cap on expansion LLM calls per session; `0` disables expansion entirely).

### 3. Four-Level Typography-First Compaction Ladder (`compiler.py`)

Replace the 3-level ladder (which capped `max_bullets_recent: 6` and `max_bullets_older: 3` on attempt 1) with a 4-level ladder:

| Level | `font_pt` | Margins (x / top / bottom in) | `max_bullets_recent` | `max_bullets_older` | `max_summary_chars` | Bullet-dropping? |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | `9.9` | `0.54 / 0.48 / 0.46` | `None` | `None` | `900` | No |
| 1 | `9.4` | `0.46 / 0.40 / 0.38` | `None` | `None` | `750` | No |
| 2 | `9.2` | `0.44 / 0.38 / 0.36` | `6` | `3` | `650` | Yes |
| 3 | `8.9` | `0.40 / 0.34 / 0.32` | `4` | `2` | `480` | Yes |

- **Backwards-compatible `max_attempts` selection:** Existing callers/tests may pass `max_attempts=3` (or `1`, `2`). When `attempts < len(_COMPACTION_LEVELS)`, select evenly spaced levels that **always include level `0` (normal, no-drop) and level `-1` (most compact)**—for example:
  - `max_attempts=1` -> `[0]`
  - `max_attempts=2` -> `[0, 3]`
  - `max_attempts=3` -> `[0, 1, 3]`
  - `max_attempts=4` -> `[0, 1, 2, 3]`
  This preserves both no-truncation on attempt 1 and maximum overflow resilience for callers requesting 3 attempts.
- **No-drop metadata on `CompileResult`:** Add `rendered_content: TailoredResumeContent`, `page_fill_ratio: float`, `remaining_pt: float`, and `dropped_bullets: bool` (true when any bullet was truncated by compaction) so the service layer knows deterministically whether an expanded candidate fit without losing bullets.

*Alternative considered:* Keeping 3 levels and removing caps only on level 0. Rejected because slight overflow (e.g., 1–2 lines) would immediately drop bullets on attempt 2 instead of slightly tightening font/margins first.

### 4. Deterministic Vertical Fill Measurement via `pypdf` (`compiler.py`)

Implement `measure_page_fill(pdf_path: Path, *, margin_top_in: float, margin_bottom_in: float, font_pt: float) -> tuple[float, float]`:
- Read page 0 from the already-opened `PdfReader` instance during `compile_one_page_resume()`.
- Walk text fragments via `page.extract_text(visitor_text=...)` and compute each fragment's page-space baseline `y` using the combined CTM and text matrix (`y = cm[1] * tm[4] + cm[3] * tm[5] + cm[5]`), ignoring empty/whitespace-only chunks.
- Subtract a descender allowance (`0.25 * font_pt`) from the lowest text baseline `min_y` to approximate the true bottom glyph edge:
  - `page_height = float(page.mediabox.height)`
  - `top_margin_pt = margin_top_in * 72.0`
  - `bottom_margin_pt = margin_bottom_in * 72.0`
  - `usable_pt = max(1.0, page_height - top_margin_pt - bottom_margin_pt)`
  - `effective_bottom = min_y - (0.25 * font_pt)`
  - `used_pt = max(0.0, (page_height - top_margin_pt) - effective_bottom)`
  - `remaining_pt = max(0.0, effective_bottom - bottom_margin_pt)`
  - `page_fill_ratio = min(1.0, max(0.0, used_pt / usable_pt))`
- If a PDF has zero extractable text fragments, return `(0.0, usable_pt)`.

*Alternative considered:* Running a second `typst query` subprocess against a `<resume-end>` metadata marker. Rejected because it doubles subprocess overhead per attempt, couples fill measurement to Typst query syntax differences between Docker (`0.13.1`) and local dev (`0.15.1`), and `pypdf` already parses the compiled PDF inside the compile loop (validated on real PDFs in this repo: sparse drafts measured `54.0%`/`61.2%`, the Akamai draft measured `87.7%` / `89.2 pt` remaining, and a dense draft measured `99.0%` / `7.2 pt` remaining).

### 5. Unused Dossier Inventory & Expansion Prompt (`prompts.py`, `llm.py`)

- **Drafting prompt calibration (`RESUME_DRAFT_SYSTEM_PROMPT`):** Replace the overly conservative `"3-4 categories, 4-6 recent bullets, 2-3 distinct bullets"` guidance with target guidance for a balanced **92–97% 1-page US Letter fill**, encouraging **3–5 relevant skill groups** (all JD-relevant verified skills) and concrete technical depth from `experience_highlights` and `verified_facts`, noting that the compiler handles tight overflow safely.
- **Deterministic unused inventory (`compute_unused_dossier_inventory(dossier, current_content, answers)`):**
  - Build normalized text corpora from `current_content` (`headline`, `summary`, `skill_groups`, `experience_sections`).
  - Collect `forbidden_terms` from `non_experience_guardrails` (`do_not_claim`) and `"none"`/`"adjacent"` gap answers so excluded items are **never** suggested for expansion.
  - **Unused skills:** iterate `dossier.skills` items and `dossier.verified_skills` (deduped, skipping forbidden terms); include any skill not matching the current rendered resume text (reusing `_matches_term` from `guardrails.py` or a shared helper).
  - **Unused experience highlights & `verified_facts`:** for each highlight bullet and `verified_facts` statement (skipping any matching forbidden terms), compute normalized content-token overlap (alphanumeric tokens len >= 3 minus stopwords) against individual rendered bullets/summary; mark as unused when no rendered bullet/summary sentence achieves high overlap (e.g., overlap ratio `< 0.55`).
  - Return a small structured dict `{unused_skills, unused_experience_highlights, unused_verified_facts}` and helper `has_unused_dossier_material(inventory) -> bool` (true when at least 1 unused skill, highlight, or verified fact exists).
- **Expansion prompt (`RESUME_EXPAND_SYSTEM_PROMPT` + `build_resume_expansion_prompt()`):**
  - Supplies the sanitized Dossier (zero PII), gap confirmations, target job posting, the **current baseline rendered content**, the **exact remaining space** (`remaining_pt`, `remaining_in`, approximate lines `int(remaining_pt // (font_pt * 1.35))`), and the **unused Dossier inventory**.
  - Instructs the LLM to preserve all strong existing content and incorporate the most JD-relevant unused verified skills, highlights, and facts without repeating bullets, inventing metrics, or touching `do_not_claim`/`none`/`adjacent` items.
- **LLM method (`TailorLlmClient.expand_tailored_resume()`):** Reuses `_invoke_with_retries()` and `tailored_resume_json_schema()` with `schema_name="tailored_resume"` and `TailoredResumePayload` — zero new schema definitions or provider plumbing.

### 6. Bounded Expansion Loop & Safe Baseline Fallback (`service.py`)

Inside `_generate_and_compile()`:
1. Run `draft_tailored_resume()` -> `enforce_tailored_guardrails()` -> `compile_one_page_resume()` to produce `baseline_compiled`.
2. Initialize `final_compiled = baseline_compiled` and `total_attempts = baseline_compiled.compile_attempts`.
3. Check expansion eligibility:
   - `settings.tailor_max_expansion_passes > 0`
   - `baseline_compiled.page_count == 1`
   - `not baseline_compiled.dropped_bullets` (do not expand a draft that already had to drop bullets to fit!)
   - `baseline_compiled.page_fill_ratio < settings.tailor_target_min_fill_ratio`
   - `inventory = compute_unused_dossier_inventory(dossier_input, baseline_compiled.rendered_content, answers)`
   - `has_unused_dossier_material(inventory)` is `True`
4. If eligible, snapshot baseline artifacts in memory (`baseline_pdf_bytes`, `baseline_typst_bytes`, `baseline_data_bytes` from `resume.pdf`, `resume.typ`, `resume_data.json`).
5. For up to `settings.tailor_max_expansion_passes`:
   - Inside a `try ... except Exception:` block (so LLM transient/validation errors or compile errors never abort an otherwise valid baseline session):
     - Call `llm_client.expand_tailored_resume(...)` -> `enforce_tailored_guardrails(...)`.
     - Re-compile into the session directory via `compile_one_page_resume(...)`.
     - Increment `total_attempts += candidate.compile_attempts`.
     - **Accept** only if `candidate.page_count == 1`, `not candidate.dropped_bullets`, and `candidate.page_fill_ratio > final_compiled.page_fill_ratio`.
     - Otherwise **reject** and restore the baseline snapshot files atomically to disk (`resume.pdf`, `resume.typ`, `resume_data.json`).
   - On any exception, restore the baseline snapshot files atomically to disk and break (keeping `final_compiled`).
6. Persist `final_compiled.rendered_content` to `tailor_session.tailored_content_json`, `final_compiled.page_count`, `total_attempts` to `tailor_session.compile_attempts`, and complete with `status = "completed"`.

*Alternative considered:* Leaving rejected expansion artifacts on disk in a separate subdirectory. Rejected because in-memory snapshot/restore keeps `data/resumes/<session_id>/` clean with exactly the 3 canonical files (`resume.typ`, `resume_data.json`, `resume.pdf`) and requires no cleanup job.

### 7. Docker Font Parity (`Dockerfile`)

Add `fonts-liberation` to the existing `apt-get install -y --no-install-recommends` list in the `runtime` stage of `Dockerfile`. `resume.typ` already lists `"Liberation Sans"` in its font fallback chain ahead of `"DejaVu Sans"` and `"New Computer Modern"`, so no template change is required for consistent sans-serif rendering in Docker.

## Risks / Trade-offs

- **[Risk] Extra LLM call latency/cost on underfilled drafts** → Mitigation: Hard-capped at `tailor_max_expansion_passes=1` (default), skipped completely when `page_fill_ratio >= 0.90` or when no unused Dossier material exists, and drafting prompt is calibrated to hit 92–97% on pass 1 in most cases.
- **[Risk] Expansion LLM returns worse, overflowing, or forbidden content** → Mitigation: Guardrails run deterministically before compiling; acceptance requires `not dropped_bullets` and strictly higher `page_fill_ratio`; any failure or rejection restores the exact baseline 1-page PDF bytes.
- **[Risk] Existing offline mocked-LLM tests enqueue a fixed number of HTTP responses** → Mitigation: During implementation, verify `backend/tests/test_tailor_engine.py` and `backend/tests/test_tailor_api.py` fixtures. Tests with sparse Dossiers or `tailor_max_expansion_passes=0` skip expansion naturally; tests whose fixtures trigger expansion MUST either explicitly mock the expansion response or assert the new behavior rather than silently relying on stale fixture counts.
- **[Risk] Cross-platform font metric differences (macOS Helvetica Neue vs. Linux Liberation Sans / CI fonts)** → Mitigation: Unit tests for `measure_page_fill()` and underfill expansion assert relative ordering (`dense > sparse`, `expanded > baseline`) and geometry bounds rather than brittle exact decimal percentages.
- **[Risk] `pypdf` CTM parsing edge cases with rotated or transformed PDFs** → Mitigation: Typst emits standard upright US Letter pages; empty/zero-height edge cases guard with `max(1.0, usable_pt)` and clamp `page_fill_ratio` to `[0.0, 1.0]`.

## Migration Plan

No database migration or client update is required. Deploy by rebuilding the Docker image (which installs `fonts-liberation` and ships the updated backend code). Rollback is a standard revert of the backend code and Docker image; existing `tailor_sessions` rows and PDFs remain fully compatible. To disable expansion without redeploying, set `OUTWALL_TAILOR_MAX_EXPANSION_PASSES=0` in `.env`.
