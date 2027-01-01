# Spec Delta

## MODIFIED Requirements

### Requirement: Expedition Execution and Funnel Telemetry
The API SHALL expose `POST /api/v1/expeditions` to run ingestion and Stage-2 filtering (supporting `auto_score: bool = True`), returning funnel counts, `trigger_source`, and `queued_for_scoring` while persisting a record retrievable via `GET /api/v1/expeditions/{id}`. When `auto_score` is `true` with an automated scorer and Dossier, it SHALL enqueue all unqueued `ready_for_flare` jobs touched by the run (not only `new_unseen`), skipping `failed` queue items.

#### Scenario: Triggering an expedition filters postings and exports pending_flare jobs
- **WHEN** a client calls `POST /api/v1/expeditions` with `company_ids: ["apple"]` and `max_batch: 25`
- **THEN** the service MUST fetch postings, apply territory/title/keyword/salary filters, persist `user_job_states`, auto-enqueue every unqueued `ready_for_flare` job produced by the run (including previously seen jobs that just resolved or were previously unqueued in `pending_flare`) when an automated scorer and Dossier exist while leaving `failed` queue items untouched and `queued_for_scoring == 0` under `manual_batch` or missing Dossier, and return an expedition object with `trigger_source`, `queued_for_scoring`, `raw_fetched`, `new_unseen`, `territory_matched`, `passed_pre_filter`, `salary_rejected`, and `ready_for_flare` counts
