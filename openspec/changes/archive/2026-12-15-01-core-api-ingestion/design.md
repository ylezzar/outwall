# Design

## Context

Outwall starts as a personal/self-hosted Day-1 application with a planned path to multi-user public hosting and native Apple (macOS/iOS) clients. The CLI prototype proved the 7 ATS connectors and Stage-2 filter rules; this slice turns those primitives into a tested, persistent FastAPI service backed by a clean relational model.

## Goals / Non-Goals

**Goals:**
- Provide a single OpenAPI 3.1 backend usable identically by a browser PWA, CLI, or SwiftUI client.
- Separate **Shared Ingestion** data (fetched once per company) from **User-Scoped** state (territories, salary floors, flare evaluations, application tracking).
- Make expedition runs idempotent across re-fetches and verifiable offline via recorded JSON fixtures.

**Non-Goals:**
- Browser/headless scraping or CAPTCHA solving for bot-blocked portals (e.g., Eightfold 403 portals remain disabled or handled via manual/email import in a later slice).
- Distributed task queues (Celery/Redis) in Slice 1 — in-process async/background execution is sufficient for Day 1.

## Decisions

### 1. Data Model Separation (Shared Catalog vs. User-Scoped State)
- **Shared tables:**
  - `companies`: `id` (slug PK), `name`, `connector_type`, `connector_config_json`, `broad_portal`, `enabled`, `last_checked_at`, `last_error`.
  - `jobs`: `id` (UUID/string PK), `company_id` FK, `external_id`, `title`, `location_raw`, `locations_json`, `team`, `url`, `posted_date`, `description_text`, `salary_min`, `salary_max`, `salary_currency`, `salary_raw`, `first_seen_at`, `last_seen_at`, with unique constraint `(company_id, external_id)`.
  - `expeditions`: `id`, `triggered_by_user_id`, `started_at`, `finished_at`, `status`, `company_ids_json`, `stats_json` (`raw_fetched`, `new_unseen`, `territory_matched`, `passed_pre_filter`, `salary_rejected`, `ready_for_flare`, `errors`).
- **User-scoped tables (`user_id` FK referencing `users.id`, seeded with `local-default` on startup):**
  - `users`: `id`, `handle`, `display_name`, `created_at`.
  - `territories`: `id`, `user_id`, `slug`, `label`, `country`, `currency`, `min_base_salary`, `priority`, `patterns_json`, `exclude_patterns_json`, `ambiguous_city_json`, `state_abbrev`.
  - `user_job_states`: `id`, `user_id`, `job_id`, `matched_territory_id`, `matched_territories_json`, `pre_score`, `matched_keywords_json`, `salary_status` (`meets_floor` | `straddles_floor` | `below_floor` | `unlisted`), `triage_status` (`filtered_location` | `filtered_title` | `filtered_keywords` | `filtered_salary` | `pending_flare` | `scored` | `saved` | `applied` | `dismissed`), `filter_reason`, `flare` (`green` | `amber` | `red` | null), `ai_score`, `best_archetype`, `dealbreakers_json`, `why_fit`, `main_gap`, `resume_angle`, `updated_at`, with unique constraint `(user_id, job_id)`.
- **Why:** Allows Day-1 zero-auth local usage while ensuring Slice 2+ and future multi-user support require zero table redesign.

### 2. Connector Abstraction & Polite Concurrency
- Define an abstract `BaseConnector` (`check()`, `list_jobs()`, `fetch_detail()`) registered in `CONNECTOR_REGISTRY`.
- Workday `N Locations` placeholder handling: when `locationsText` matches `\d+ locations?` or `multiple locations`, Stage 2 defers territory rejection until after `fetch_detail()` resolves `additionalLocations`, provided title/keyword checks pass first.
- Apple location normalization: read `loc_obj["name"]` (fallback `city`) alongside `stateProvince`/`countryName`, and merge multi-location duplicates by `positionId` before storing.

### 3. Multi-Format Salary Parsing & Parity Policy
- Extract annual base ranges (`$150,400 - $277,600`, `between $150,400 and $277,600`, `157,500 USD – 299,000 USD`, `CA$155,000–$195,000`, `$160k - $210k`), ignoring hourly wages (`$55/hr`) and non-compensation figures (`< 60,000` or `> 500,000`).
- Policy invariant: `below_floor` rejects ONLY when `effective_max < min_base_salary`. `unlisted` ALWAYS passes.

### 4. Storage Engine Choice
- SQLAlchemy 2.0 + Alembic targeting SQLite (`sqlite+pysqlite:///./data/outwall.db`) out of the box, using portable column types (`JSON`, `DateTime(timezone=True)`, `String`, `Integer`) so switching `DATABASE_URL` to PostgreSQL works cleanly.

## Risks / Trade-offs

- **Upstream ATS schema drift:** Public JSON endpoints (Apple `/api/v1/search`, Workday CXS) are undocumented. Mitigated by per-company error isolation during expeditions and `/api/v1/companies/check` health diagnostics.
- **Synchronous expedition timeout on large portals:** Fetching details for 50+ Workday/Apple jobs can take 30–90s. Mitigated in Slice 1 by capping `max_batch` per expedition (default 50) and running detail fetches in a bounded thread/async pool (`max_workers=4`); full background queue moves to Slice 4.
