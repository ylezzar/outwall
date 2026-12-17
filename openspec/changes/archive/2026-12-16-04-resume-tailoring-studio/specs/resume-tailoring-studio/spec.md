# resume-tailoring-studio Specification

## Purpose

Provide a user-scoped, strictly truthful resume tailoring studio that identifies up to five missing job-description skills against the candidate's Dossier, learns confirmed skills and non-experience boundaries back into the Dossier without inventing metrics, compiles a strictly 1-page PDF stored locally outside git, and generates role-specific interview preparation notes.

## ADDED Requirements

### Requirement: User-Scoped Tailor Session Persistence and Version History
The system SHALL persist resume tailoring sessions in a user-scoped `tailor_sessions` store (`user_id` FK and `job_id` FK) isolated per user, and SHALL expose `GET /api/v1/tailor/sessions/{session_id}` (returning session metadata, status, gap questions and answers, tailored resume payload, interview preparation notes, PDF page count, and PDF filename) and `GET /api/v1/jobs/{job_id}/tailor/sessions` (returning version history for that job ordered newest first).

#### Scenario: Listing job tailor sessions returns newest-first version history isolated by user
- **WHEN** user A creates two tailor sessions for a job and user B creates one tailor session for the same shared job, and user A requests `GET /api/v1/jobs/{job_id}/tailor/sessions`
- **THEN** the API MUST return `200 OK` with only user A's two sessions ordered from newest to oldest, and requesting user B's `session_id` as user A MUST return `404 Not Found`

#### Scenario: Fetching a missing tailor session or job returns 404
- **WHEN** a client requests `GET /api/v1/tailor/sessions/nonexistent` or `GET /api/v1/jobs/nonexistent/tailor/sessions`
- **THEN** the API MUST return `404 Not Found`

### Requirement: JD Gap Extraction with Deterministic Dossier and Guardrail Suppression
The system SHALL expose `POST /api/v1/jobs/{job_id}/tailor/sessions` to compare `description_text` against the user's Dossier via a configured LLM provider (`gemini`, `openai`, `anthropic`, or `ollama`), suppress skills already in the Dossier or `non_experience_guardrails`, and cap questions at 5. It SHALL enter `awaiting_gap_answers` for 1–5 gaps or immediately generate and complete when 0 gaps remain.

#### Scenario: Gap extraction suppresses already-known Dossier skills and non_experience items and caps at 5
- **WHEN** a client calls `POST /api/v1/jobs/{job_id}/tailor/sessions` and the mocked LLM returns 7 candidate JD gaps where 1 matches a Dossier `verified_skills` / `experience_highlights` entry (`DPDK`), 1 matches a `non_experience_guardrails` entry with `do_not_ask_again=True` (`FPGA RTL`), and 5 are genuinely unknown (`Wireshark`, `eBPF`, `gRPC`, `BGP`, `Kubernetes`, plus a 6th unknown `Terraform`)
- **THEN** the API MUST return `201 Created` with `status == "awaiting_gap_answers"`, suppress `DPDK` and `FPGA RTL`, cap `gap_questions` to at most 5 items (`Terraform` truncated), and persist the session

#### Scenario: Zero remaining gaps skips Skill Check and completes generation immediately
- **WHEN** a client calls `POST /api/v1/jobs/{job_id}/tailor/sessions` and deterministic suppression leaves 0 gap questions
- **THEN** the service MUST bypass `awaiting_gap_answers`, run resume generation and 1-page PDF compilation in the same flow, and return `status == "completed"` with `page_count == 1` and populated `interview_prep`

#### Scenario: Missing job, missing Dossier, empty JD, or manual_batch provider returns explicit client error
- **WHEN** a client calls `POST /api/v1/jobs/{job_id}/tailor/sessions` with an unknown `job_id`, before configuring a Dossier, on a job without `description_text`, or with `provider == "manual_batch"`
- **THEN** the API MUST return `404 Not Found` for an unknown job and `400 Bad Request` for missing Dossier, missing `description_text`, or unsupported `manual_batch`

### Requirement: Gap Confirmation, Truthful Dossier Learning, and No-Fabrication Guardrails
The system SHALL expose `POST /api/v1/tailor/sessions/{session_id}/confirm` accepting `"confirmed"`, `"adjacent"`, or `"none"` answers, persisting opted-in Dossier updates (`save_to_dossier` or `remember_non_experience`), restricting `"adjacent"` items to interview prep only, and blocking fabricated metrics or `do_not_claim` violations on the resume.

#### Scenario: Confirmed skill with Save to Dossier persists without fabricating metrics
- **WHEN** a user answers a gap question for `"Wireshark"` with `status: "confirmed"`, `user_context: ""`, and `save_to_dossier: true` via `POST /api/v1/tailor/sessions/{session_id}/confirm`
- **THEN** `"Wireshark"` MUST be appended to the user's Dossier skills without inventing quantitative metrics, any generated resume bullet referencing `"Wireshark"` MUST contain no unverified numeric metrics not present in the Dossier or user input, and the session MUST complete with `page_count == 1`

#### Scenario: Adjacent skill appears only in interview prep and never on the PDF resume
- **WHEN** a user answers a gap question for `"eBPF"` with `status: "adjacent"` and `user_context: "Read BCC trace scripts in lab"`
- **THEN** `"eBPF"` MUST appear in `interview_prep.gap_talking_points`, MUST NOT appear in the tailored resume's skills, summary, or experience sections, and MUST NOT be added to Dossier `verified_skills`

#### Scenario: Rejected skill with remember_non_experience suppresses future prompts on other jobs
- **WHEN** a user answers a gap question for `"Kubernetes"` with `status: "none"` and `remember_non_experience: true`, and later starts a new tailor session for a second job whose JD also mentions `"Kubernetes"`
- **THEN** `"Kubernetes"` MUST be excluded from the first resume, persisted in the user's Dossier `non_experience_guardrails` (`do_not_claim=True`, `do_not_ask_again=True`), and deterministically suppressed from `gap_questions` in the second job's tailor session

#### Scenario: Post-generation guardrail verification blocks forbidden claims or unverified metrics
- **WHEN** a mocked LLM draft violates `non_experience_guardrails`, claims a `"none"`/`"adjacent"` skill in resume text, or attaches fabricated numeric metrics to a metric-less confirmed skill
- **THEN** the service MUST strip/correct or reject the offending content before compiling the PDF so forbidden skills or ungrounded metrics never reach the compiled PDF

### Requirement: Strict 1-Page Typst PDF Compilation, Local Storage, and Streaming
The system SHALL inject a local-only candidate header (never stored in `dossiers` or sent to LLMs), compile an ATS-friendly Typst PDF offline under gitignored `data/resumes/<session_id>/`, enforce a strict 1-page gate via compaction/trim retries (never serving `> 1` page), and stream it at `GET /api/v1/tailor/sessions/{session_id}/pdf` as `<Name>_Resume.pdf`.

#### Scenario: Overflowing resume triggers compaction/trim retry and produces a strict 1-page PDF
- **WHEN** the initial Typst compilation renders 2 pages due to verbose bullet content
- **THEN** the compiler pipeline MUST compact layout spacing / trim lower-priority bullets and re-compile until `page_count == 1`, store the artifacts under `data/resumes/<session_id>/`, and persist `page_count == 1` and `compile_attempts >= 2`

#### Scenario: PDF endpoint streams valid 1-page PDF with recruiter-clean filename and gitignore protection
- **WHEN** a client requests `GET /api/v1/tailor/sessions/{session_id}/pdf?download=true` for a completed session
- **THEN** the API MUST return `200 OK` with `Content-Type: application/pdf`, `Content-Disposition: attachment; filename="<Name>_Resume.pdf"`, valid 1-page PDF bytes, and `data/resumes/` artifacts MUST remain excluded from git tracking via `.gitignore`

#### Scenario: Irreducible overflow or missing PDF never serves a multi-page PDF
- **WHEN** a session remains in `awaiting_gap_answers` or `failed` (including exceeding 1 page after max compaction retries) and a client calls `GET /api/v1/tailor/sessions/{session_id}/pdf`
- **THEN** the API MUST return `409 Conflict` and MUST NOT return a multi-page PDF

### Requirement: Interview Preparation Notes Generation
Each completed tailor session SHALL generate structured `interview_prep` notes containing `matched_keywords` (JD terms verified in the Dossier or confirmed by the user) and `gap_talking_points` (truthful framing for `adjacent` skills and remaining `none`/unaddressed JD gaps).

#### Scenario: Completed session includes matched keywords and gap talking points
- **WHEN** a tailor session reaches `status == "completed"` with at least one `"adjacent"` or `"none"` gap answer
- **THEN** `GET /api/v1/tailor/sessions/{session_id}` MUST return `interview_prep` with non-empty `matched_keywords` and `gap_talking_points` referencing the adjacent/gap items truthfully

### Requirement: Offline Mocked-LLM and Typst Verification Suite
All automated backend tests for `resume-tailoring-studio` MUST mock LLM HTTP responses with zero live network calls while executing real offline `typst compile` compilation, and MUST run as part of `make check` and CI (`.github/workflows/ci.yml`).

#### Scenario: Offline suite verifies LLM mocks, Dossier updates, and real Typst compilation
- **WHEN** `pytest` runs in CI or locally via `make check` without network access or LLM API keys
- **THEN** tests MUST verify gap suppression, `confirmed`/`adjacent`/`none` Dossier updates, no-fabricated-metrics enforcement, real `typst compile` 1-page PDF verification, `> 1` page compaction retry, and user isolation
