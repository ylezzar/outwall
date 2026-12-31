# Spec Delta

## MODIFIED Requirements

### Requirement: Strict 1-Page Typst PDF Compilation, Local Storage, and Streaming
The system SHALL inject a local-only candidate header (never stored in `dossiers` or sent to LLMs), compile an ATS-friendly Typst PDF offline under gitignored `data/resumes/<session_id>/`, enforce a strict 1-page gate via typography-first compaction before bullet trimming (never truncating bullets on attempt 1 and never serving `> 1` page), persist the exact rendered content matching the compiled PDF, and stream it at `GET /api/v1/tailor/sessions/{session_id}/pdf` as `<Name>_Resume.pdf`.

#### Scenario: Attempt 1 preserves all drafted bullets when they fit on 1 page
- **WHEN** a tailored resume draft contains more than 6 bullets in the most recent role or more than 3 bullets in an earlier role and all bullets fit on 1 US Letter page at the default layout
- **THEN** the compiler MUST render all bullets on attempt 1 without truncation, compile to `page_count == 1` with `compile_attempts == 1`, and persist `tailored_content_json` matching the exact rendered content

#### Scenario: Slight overflow compacts typography before dropping bullets
- **WHEN** the initial Typst compilation slightly exceeds 1 page and fits on 1 page with tighter margins, font size, and spacing without removing bullets
- **THEN** the compiler MUST retry with typography-only compaction before applying bullet caps, preserve every bullet, and return `page_count == 1` with `compile_attempts == 2`

#### Scenario: Overflowing resume triggers compaction/trim retry and produces a strict 1-page PDF
- **WHEN** the initial Typst compilation renders 2 pages due to verbose bullet content that exceeds typography-only compaction
- **THEN** the compiler pipeline MUST compact layout spacing and trim lower-priority bullets and re-compile until `page_count == 1`, persist the rendered content matching the PDF, store the artifacts under `data/resumes/<session_id>/`, and persist `page_count == 1` and `compile_attempts >= 2` (respecting caller-provided `max_attempts`, including `max_attempts=3`)

#### Scenario: PDF endpoint streams valid 1-page PDF with recruiter-clean filename and gitignore protection
- **WHEN** a client requests `GET /api/v1/tailor/sessions/{session_id}/pdf?download=true` for a completed session
- **THEN** the API MUST return `200 OK` with `Content-Type: application/pdf`, `Content-Disposition: attachment; filename="<Name>_Resume.pdf"`, valid 1-page PDF bytes, and `data/resumes/` artifacts MUST remain excluded from git tracking via `.gitignore`

#### Scenario: Irreducible overflow or missing PDF never serves a multi-page PDF
- **WHEN** a session remains in `awaiting_gap_answers` or `failed` (including exceeding 1 page after max compaction retries) and a client calls `GET /api/v1/tailor/sessions/{session_id}/pdf`
- **THEN** the API MUST return `409 Conflict` and MUST NOT return a multi-page PDF

### Requirement: Offline Mocked-LLM and Typst Verification Suite
All automated backend tests for `resume-tailoring-studio` MUST mock LLM HTTP responses with zero live network calls while executing real offline `typst compile` compilation, and MUST run as part of `make check` and CI (`.github/workflows/ci.yml`).

#### Scenario: Offline suite verifies LLM mocks, Dossier updates, and real Typst compilation
- **WHEN** `pytest` runs in CI or locally via `make check` without network access or LLM API keys
- **THEN** tests MUST verify gap suppression, `confirmed`/`adjacent`/`none` Dossier updates, no-fabricated-metrics enforcement, real `typst compile` 1-page PDF verification, attempt-1 no-truncation, typography-first compaction retry, `> 1` page bullet-trim compaction, deterministic page fill measurement, bounded underfill expansion with guardrail enforcement, sparse-Dossier expansion skip, failed-expansion fallback to baseline 1-page PDF, and user isolation

## ADDED Requirements

### Requirement: Deterministic PDF Vertical Page Fill Measurement
After compiling a 1-page PDF, the compiler SHALL deterministically compute `page_fill_ratio` (in `[0.0, 1.0]`) and `remaining_pt` from the lowest rendered text baseline against the active page height and top/bottom margins without external subprocess calls or new dependencies.

#### Scenario: Underfilled and nearly full 1-page PDFs report accurate vertical fill metrics
- **WHEN** the compiler renders a sparse 1-page resume and a dense 1-page resume
- **THEN** the sparse resume MUST report a strictly lower `page_fill_ratio` and strictly higher `remaining_pt` than the dense resume, both bounded within valid page geometry

### Requirement: Bounded Grounded Underfill Expansion Pass
When a baseline 1-page PDF compiles below `tailor_target_min_fill_ratio`, `tailor_max_expansion_passes > 0`, and unused verified Dossier material exists, the tailoring service SHALL run at most `tailor_max_expansion_passes` (default `1`) grounded LLM expansion pass supplying the current draft, remaining space, and unused Dossier inventory.

#### Scenario: Underfilled baseline with unused Dossier material triggers one expansion pass
- **WHEN** a baseline draft compiles to 1 page with `page_fill_ratio < tailor_target_min_fill_ratio` and the candidate's Dossier contains unused verified skills, experience highlights, or `verified_facts`
- **THEN** the service MUST invoke one expansion pass with the remaining space and unused Dossier items, re-compile through the 1-page gate, accept the expanded PDF when it fits on 1 page without bullet-dropping compaction and strictly increases `page_fill_ratio`, and persist the expanded rendered content in `tailored_content_json`

#### Scenario: Sparse Dossier or disabled expansion skips the expansion LLM call
- **WHEN** a baseline draft compiles below `tailor_target_min_fill_ratio` but either no meaningful unused verified Dossier material remains or `tailor_max_expansion_passes == 0`
- **THEN** the service MUST skip the expansion LLM call, complete with the baseline 1-page PDF, and make no extra LLM request

### Requirement: Guardrail Enforcement and Baseline Fallback on Expansion
Every expanded resume draft MUST pass through the same post-generation truthfulness guardrails before PDF compilation, and any rejected or failed expansion MUST fall back cleanly to the baseline valid 1-page PDF without failing the session.

#### Scenario: Expansion draft violating guardrails is sanitized before compiling
- **WHEN** the mocked LLM expansion response introduces a `do_not_claim` skill, an `"adjacent"` or `"none"` gap item, or an unverified numeric metric on a metric-less confirmed skill
- **THEN** the service MUST strip or sanitize the offending content before compiling the expanded PDF so forbidden skills and fabricated metrics never reach the compiled PDF

#### Scenario: Expansion error or bullet-dropping overflow falls back to baseline 1-page PDF
- **WHEN** the expansion LLM call fails (HTTP or validation error), does not strictly increase `page_fill_ratio`, or overflows past typography-only compaction
- **THEN** the service MUST restore and keep the baseline valid 1-page PDF and rendered content on disk, complete with `status == "completed"` and `page_count == 1`, and MUST NOT serve or persist the rejected expansion output
