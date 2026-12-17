# Spec Delta

## ADDED Requirements

### Requirement: Flare Inspector Tailor Resume Entry Point and Badge
The Flare Feed Inspector (`JobInspector`) SHALL display a `"Tailor Resume"` button for any selected job and a tailored-resume badge when one or more completed or saved tailor sessions exist for that job (and job list items SHALL show a compact tailored indicator when `tailored_resume_count > 0`).

#### Scenario: Inspector renders Tailor Resume action and tailored badge
- **WHEN** the user inspects a job with `tailored_resume_count == 0` vs. a job with `tailored_resume_count == 2`
- **THEN** both views MUST display the `"Tailor Resume"` button, and the second job MUST show a badge indicating `2` tailored resume versions exist (plus an `"Applied w/ Tailored"` indicator when `applied_tailor_session_id` is set)

### Requirement: Three-Step Resume Tailoring Studio Drawer
Clicking `"Tailor Resume"` SHALL open an accessible Tailoring Studio dialog (`role="dialog"`) that suppresses Flare Feed single-key triage shortcuts while open and guides the user through three steps: Skill Check (0–5 fast gap cards with `Yes`, `Adjacent`, and `No` actions/toggles), Generating (progress and error/retry state), and Review & Apply (embedded PDF preview, recruiter-clean Download button, `Interview Talking Points` tab, version switcher, and one-click `"Mark Applied"`).

#### Scenario: User completes Skill Check, previews 1-page PDF, views talking points, and marks applied
- **WHEN** the user clicks `"Tailor Resume"` on a job, answers 2 gap cards (`Yes, I have this` + `Save to Dossier` on one, `No` + `Don't ask again` on the other), and submits
- **THEN** the drawer MUST show the Generating progress state, transition to Review & Apply with an embedded PDF preview, recruiter-clean Download link, `Interview Talking Points` tab, and clicking `"Mark Applied"` MUST call `PATCH /api/v1/jobs/{id}/status` with `triage_status: "applied"` and `applied_tailor_session_id`, refreshing the job list, inspector, and Dossier query caches

#### Scenario: Single-key shortcuts are suppressed inside the Tailoring Studio dialog
- **WHEN** the Tailoring Studio dialog (`role="dialog"`) is open and the user types `j`, `k`, `s`, `a`, `x`, or `o` inside a 1-line detail input
- **THEN** the characters MUST enter the input normally and MUST NOT change the selected job or trigger Flare Feed triage mutations

#### Scenario: Existing tailor sessions open directly in Review & Apply with option to start a new version
- **WHEN** the user clicks `"Tailor Resume"` on a job that already has completed tailor session versions
- **THEN** the drawer MUST allow immediately reviewing existing versions (PDF preview, download, talking points) or starting a new tailoring pass (`POST /api/v1/jobs/{job_id}/tailor/sessions`)

### Requirement: Offline Mocked Tailoring Studio Verification Suite
Automated Vitest component tests and Playwright E2E smoke tests SHALL verify the `"Tailor Resume"` button/badge, 3-step Skill Check -> Generating -> Review & Apply flow, Talking Points tab, recruiter-clean PDF download trigger, and `"Mark Applied"` linking offline using mocked OpenAPI-typed JSON and PDF fixtures.

#### Scenario: Vitest and Playwright pass offline for Tailoring Studio workflows
- **WHEN** `make web-check` runs in CI or locally without a live backend
- **THEN** Vitest and Playwright MUST exercise the Tailoring Studio drawer, gap toggles, PDF preview/download, talking points, and `"Mark Applied"` state updates with zero external network requests
