# digest-notifications Specification

## Purpose

Deliver concise, deduplicated job digest notifications via environment-configured webhook, ntfy, or SMTP email adapters whenever newly scored roles meet a user's Flare threshold, including direct posting links and salary vs. regional floor summaries.

## Requirements

### Requirement: Environment-Only Notification Adapters (Webhook, ntfy, Email)
The system SHALL support `webhook`, `ntfy`, and `email` (SMTP) notification adapters configured exclusively via `.env` / environment variables, never storing channel secrets in the database or returning credentials over any API response, and supporting injected offline transports in tests.

#### Scenario: Configured channels deliver alerts over mocked transports without leaking secrets
- **WHEN** `OUTWALL_NOTIFY_WEBHOOK_URL`, `OUTWALL_NOTIFY_NTFY_URL`, and `OUTWALL_NOTIFY_SMTP_HOST` (with recipient) are configured and a digest dispatches against mocked HTTP and SMTP transports
- **THEN** each configured adapter MUST send one formatted alert via its mocked transport while unconfigured channels are skipped and API status payloads expose only non-secret configuration flags

### Requirement: Threshold-Filtered Digest with Direct Links and Salary vs. Floor Summary
Digest notifications SHALL fire ONLY when at least one unnotified scored job meets the configured Flare threshold (`"green"` only, or `"green"` and `"amber"`), formatting each job's title, company, flare and AI score, direct posting URL, matched territory, and salary vs. floor summary (explicitly preserving `"unlisted"` salaries).

#### Scenario: Zero qualifying unnotified jobs sends zero notifications
- **WHEN** newly scored jobs consist only of Red or Amber Flares while `notify_min_flare == "green"`, or all Green Flares already have `notified_at` populated
- **THEN** the notification service MUST send zero webhook, ntfy, or email requests

#### Scenario: Qualifying Green Flares format direct links and salary vs. floor context
- **WHEN** two unnotified Green Flare roles are scored—one `meets_floor` (`CAD 220,000 - 250,000 vs. floor CAD 190,000`) and one `unlisted` (`Salary unlisted vs. floor CAD 190,000`)
- **THEN** the delivered digest payload MUST include both jobs with their direct ATS `url`, Flare verdict, AI score, matched territory, and accurate salary vs. floor summary

### Requirement: Per-Job Deduplication via notified_at and Atomic Failure Safety
The notification service SHALL stamp `user_job_states.notified_at` ONLY when at least one configured adapter succeeds, ensuring notified roles are never alerted twice while failed deliveries remain eligible for retry.

#### Scenario: Already-notified jobs are skipped on subsequent digest passes
- **WHEN** a digest succeeds for Job A and stamps `user_job_states.notified_at`, and a second digest pass runs immediately afterward
- **THEN** Job A MUST be excluded from the second pass so it is never alerted twice

#### Scenario: Total adapter failure leaves notified_at unset for retry
- **WHEN** all configured notification adapters fail (e.g., mocked HTTP 500 or SMTP error) during a digest dispatch
- **THEN** `user_job_states.notified_at` MUST remain `NULL` so the next digest pass retries delivery

### Requirement: Synthetic Test Notification Action
The notification service SHALL support sending a synthetic test notification across all currently configured adapters, returning per-channel delivery results (`channel`, `ok`, `detail`, `error`) without modifying any `user_job_states.notified_at` timestamps.

#### Scenario: Test notification exercises adapters without mutating job state
- **WHEN** a client triggers a test notification via mocked transports
- **THEN** every configured adapter MUST receive a clearly labeled test message, return per-channel status results, and leave all `user_job_states.notified_at` columns unchanged
