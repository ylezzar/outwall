# Design

## Context

See `proposal.md` (`Why`) for the three structural gaps preventing reliable remote-in-Canada targeting today.

Currently:
- `backend/src/outwall/filtering/territory.py` evaluates each location token against flat `patterns_json`, `exclude_patterns_json`, `ambiguous_city_json`, and `state_abbrev` using OR semantics. There is no concept of requiring a remote indicator alongside a geographic match.
- `NormalizedJob` (`backend/src/outwall/connectors/base.py`) has no `workplace_type` field, so structured remote/hybrid/onsite metadata returned by Ashby, Lever, SmartRecruiters, Workday, Apple, and Amazon is dropped during ingestion.
- `jobs` (shared catalog) has no `workplace_type` column, and `territories` (user-scoped) has no `remote_only` column.
- `backend/seed/defaults.json` seeds 6 regional territories (`bay_area`, `washington_us`, `san_diego`, `new_york`, `vancouver_bc`, `toronto_on`), none representing remote roles across Canada or the United States. `seed_defaults()` intentionally skips seeding when a user already has territories, so existing databases need non-destructive UI presets.

## Goals / Non-Goals

**Goals:**
- Keep `workplace_type` on the shared `jobs` catalog and `remote_only` on user-scoped `territories` so multi-user isolation holds cleanly.
- Normalize structured ATS remote/hybrid/onsite metadata consistently without fabricating `"remote"` for mixed on-site + virtual postings.
- Guarantee zero regression for existing `remote_only == False` territories and reject false positives (`"Montreal, QC, Canada"`, `"Remote - CA"`, `"Remote (Candidates can be based in US)"`, mixed `["Remote - US", "Montreal, QC, Canada"]`).
- Give fresh databases `remote_canada` and `remote_us` automatically while offering existing databases safe, one-click `Add Remote - Canada` and `Add Remote - US` presets in both Web and Apple clients.
- Maintain byte-for-byte OpenAPI 3.1 contract parity across backend, Web, and Apple generated clients.

**Non-Goals:**
- Parsing free-text job description bodies (`description_text`) to infer remote status.
- Retroactively re-running Stage-2 filtering on territory save (previously `filtered_location` jobs re-evaluate on the next expedition).
- Introducing `onsite_only` or `hybrid_only` territory modes.
- Modifying Stage-3 AI scoring prompts, hard rules, or Resume Tailoring Studio.

## Decisions

### 1. Data Model Separation & Migration (`0007_remote_territories.py`)

- **Shared Ingestion Table (modified):** `jobs`
  - `workplace_type`: `String(16)`, `nullable=True`, `default=None` — canonical values `"remote"`, `"hybrid"`, `"onsite"`, or `None`.
- **User-Scoped Table (modified):** `territories` (`user_id` FK -> `users.id`)
  - `remote_only`: `Boolean`, `nullable=False`, `default=False`, `server_default=sa.false()` (SQLite `0`, Postgres `false`).
- **Idempotency & Reversibility:**
  - Migration `0007_remote_territories` chains from `0006_dossier_experience_guardrails`.
  - Follow the repo's established pattern (`0004_dossier_education_publications.py`, `0006_dossier_experience_guardrails.py`): inspect existing columns with `sa.inspect(bind)` before adding/dropping columns inside `op.batch_alter_table(...)` so upgrades and downgrades are safe, idempotent, and SQLite/Postgres compatible.
- **Alternative considered:** Adding a separate `workplace_mode` enum table or JSON bag on `territories`. Rejected because a single `remote_only: bool` on `territories` and nullable `workplace_type: String(16)` on `jobs` is minimal, index/filter friendly, and backwards-compatible with every existing client.

### 2. Per-Connector `workplace_type` Normalization

Add `WorkplaceType = Literal["remote", "hybrid", "onsite"]` and `workplace_type: WorkplaceType | None = None` to `NormalizedJob` (`backend/src/outwall/connectors/base.py`), plus a small shared helper (e.g., `normalize_workplace_type(raw: str | None) -> WorkplaceType | None`) to avoid duplicate string normalization.

| Connector | Structured Source Fields | Normalization Rule |
| --- | --- | --- |
| **Ashby** (`ashby.py`) | `workplaceType`, `isRemote` | Normalize `workplaceType` first (`"remote"`, `"hybrid"`, `"onsite"`). If absent/unrecognized and `isRemote is True`, emit `"remote"`; else `None`. |
| **Lever** (`lever.py`) | `workplaceType` | Map case-insensitively: `"remote"` -> `"remote"`, `"hybrid"` -> `"hybrid"`, `"onsite"` / `"on-site"` -> `"onsite"`, `"unspecified"` / missing -> `None`. |
| **SmartRecruiters** (`smartrecruiters.py`) | `location.hybrid`, `location.remote` (list & detail) | If `location.hybrid is True` -> `"hybrid"`; else if `location.remote is True` -> `"remote"`; else `None`. In `fetch_detail`, update `job.workplace_type` if detail supplies a non-`None` value (do not wipe a list-derived value with `None`). |
| **Workday** (`workday.py`) | `remoteType` (list & detail) | Normalize `remoteType` string (`"remote"` -> `"remote"`, `"hybrid"` -> `"hybrid"`, `"on-site"` / `"onsite"` / `"in office"` -> `"onsite"`). Preserve list value if detail omits it; prefer detail value when present. |
| **Apple** (`apple.py`) | `homeOffice` (list & detail) | If `homeOffice is True` -> `"remote"`; else `None`. Merge cleanly in `fetch_detail`. |
| **Amazon** (`amazon.py`) | `location_type`, location entries | If `location_type` normalizes to `"virtual"` / `"remote"`, emit `"remote"`. Otherwise, emit `"remote"` ONLY when `locations` is non-empty and **every** entry contains an explicit virtual/remote indicator. Mixed on-site + virtual postings MUST remain `None` (never promoted to job-level `"remote"`). |
| **Greenhouse** (`greenhouse.py`) | None guaranteed in standard board JSON | Leave `None` unless a structured metadata field is present in the payload. Location-string matching handles `"Remote - Canada"` etc. |

**Expedition Persistence & Cached Detail Reuse (`backend/src/outwall/services/expedition.py`):**
- On insert: copy `norm_job.workplace_type` to `job.workplace_type`.
- On re-ingestion: update `job.workplace_type` when `norm_job.workplace_type is not None`; when the incoming Workday summary row omits `remoteType` (`norm_job.workplace_type is None`) and the cached `job.workplace_type` is already populated, carry `job.workplace_type` onto `norm_job.workplace_type` so cached detail reuse does not drop remote eligibility.
- In `_apply_detail_to_job(job, detailed)`: persist `job.workplace_type = detailed.workplace_type` when non-`None`.
- Pass `workplace_type=norm_job.workplace_type` (or `job.workplace_type`) into both `evaluate_pre_detail()` and `evaluate_full_job()`.

### 3. Deterministic `remote_only` Territory Matching Algorithm

Update `match_territories(locations, location_raw, territories, *, workplace_type: str | None = None)` in `backend/src/outwall/filtering/territory.py` and thread `workplace_type: str | None = None` through `evaluate_pre_detail()` and `evaluate_full_job()` in `pipeline.py`:

```python
_REMOTE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?:remote|virtual|work\s+from\s+home|wfh|home\s+office|telecommute|telework|distributed)"
    r"(?![A-Za-z0-9])",
    re.I,
)
_NON_REMOTE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?:hybrid|on[\s-]?site|in[\s-]?office|in[\s-]?person)"
    r"(?![A-Za-z0-9])",
    re.I,
)
_STANDALONE_REMOTE_RE = re.compile(
    r"^\s*(?:remote|virtual|work\s+from\s+home|wfh|telecommute|telework)(?:\s+only)?\s*$",
    re.I,
)
```

For each `territory` ordered by `(priority, slug)` (the same algorithm applies to any `remote_only` territory, including `remote_canada` and `remote_us`):
- If `not territory.remote_only`: run existing `_matches_territory_token(tok, territory)` logic unchanged.
- If `territory.remote_only`:
  1. Compute job-level remote context:
     - `has_standalone_remote = any(_STANDALONE_REMOTE_RE.match(tok) for tok in tokens)`
     - `job_is_non_remote = workplace_type in {"hybrid", "onsite"}`
     - `job_remote_context = (workplace_type == "remote") or (has_standalone_remote and not job_is_non_remote)`
  2. A posting matches `territory` **iff** there exists a single token `tok` in `tokens` such that:
     - `tok` does NOT match `_NON_REMOTE_TOKEN_RE`;
     - `tok` satisfies geographic matching for `territory` (same `exclude_patterns_json`, `ambiguous_city_json`, `patterns_json`, and `state_abbrev` checks, **plus** when `territory.country.upper() == "CA"`, exact-case word-bounded `CAN` regex `re.compile(r"(?<![A-Za-z0-9])CAN(?![A-Za-z0-9])")` — no `re.I` so lowercase English `"can"` never matches);
     - AND either `tok` matches `_REMOTE_TOKEN_RE` OR (`job_remote_context` and not `job_is_non_remote`).

**Key properties:**
- **No cross-token leakage:** `["Remote - US", "Montreal, QC, Canada"]` with `workplace_type=None` fails because `"Remote - US"` is not Canada, `"Montreal, QC, Canada"` has no remote cue, and `"Remote - US"` is not a standalone unqualified remote token.
- **No California / English-word false positives:** `remote_canada` has `state_abbrev: null`, so `"Remote - CA"` does not match; case-sensitive `CAN` ignores `"Candidates can be based in US"`.
- **Hybrid overrides standalone remote:** `["Remote", "Canada"]` with `workplace_type="hybrid"` fails because `job_is_non_remote` is `True`.
- **Priority tie-breaking preserved:** `"Toronto, ON, Canada (Remote)"` matches both `toronto_on` (priority `6`) and `remote_canada` (priority `7`), so `matched_territory` is `toronto_on` and `matched_territories` is `["toronto_on", "remote_canada"]`.

### 4. Default Seed & Existing-DB Upgrade Experience

- Add `remote_canada` and `remote_us` to `backend/seed/defaults.json`:
  ```json
  {
    "slug": "remote_canada",
    "label": "Remote - Canada",
    "country": "CA",
    "currency": "CAD",
    "min_base_salary": 155000,
    "priority": 7,
    "state_abbrev": null,
    "remote_only": true,
    "patterns": [
      "canada",
      "british columbia",
      "alberta",
      "saskatchewan",
      "manitoba",
      "ontario",
      "quebec",
      "québec",
      "new brunswick",
      "nova scotia",
      "prince edward island",
      "newfoundland"
    ],
    "exclude_patterns": [],
    "ambiguous_city": {}
  },
  {
    "slug": "remote_us",
    "label": "Remote - US",
    "country": "US",
    "currency": "USD",
    "min_base_salary": 165000,
    "priority": 8,
    "state_abbrev": null,
    "remote_only": true,
    "patterns": [
      "united states",
      "usa",
      "u.s.a.",
      "u.s.",
      "us"
    ],
    "exclude_patterns": [],
    "ambiguous_city": {}
  }
  ```
- Canada patterns are kept strictly to Canadian country/province names (no broad `"north america"` or `"americas"`) so `"Remote - North America (US only)"` never false-matches `remote_canada`, while `"Remote - North America (US & Canada)"` still matches via `"canada"` and `remote_us` matches via `"us"` in `"US only"`.
- US patterns use word-bounded country names (`united states`, `usa`, `u.s.a.`, `u.s.`, `us`) and no two-letter state codes, so state abbreviations such as `CA` or `OR` never match English prose or Canadian country codes.
- `seed_defaults()` copies `remote_only=bool(item.get("remote_only", False))` and still ONLY runs when a user has zero territories — never clobbering existing DBs.
- Both Web (`TerritoriesPage.tsx`) and Apple (`TerritoriesView.swift`) offer one-click **`Add Remote - Canada`** and **`Add Remote - US`** preset buttons whenever no draft has the matching `remote_canada` / `remote_us` slug.

### 5. REST API, OpenAPI 3.1, and Client Contracts

- `TerritoryUpsert` & `TerritoryResponse`: add `remote_only: bool = False`.
- `routes_territories.py`: persist `existing.remote_only = item.remote_only` on update and `remote_only=item.remote_only` on insert.
- `JobSummaryResponse` (inherited by `JobDetailResponse`) & `PendingBatchJobItem`: add `workplace_type: WorkplaceType | None = None`.
- `routes_jobs.py`: add optional query param `workplace_type: Literal["remote", "hybrid", "onsite"] | None = Query(default=None)` and filter `Job.workplace_type == workplace_type` when supplied (FastAPI returns `422` for invalid values automatically).
- Export `docs/openapi.json` via `make openapi`, regenerate `web/src/api/generated.ts` via `make web-types`, and regenerate Swift DTOs via `make apple-types`.

## Risks / Trade-offs

- **English prose `"can"` or US state `"CA"` false positives** -> Mitigated by case-sensitive ISO-3 `CAN` regex and `state_abbrev: null` on `remote_canada`.
- **Mixed multi-location postings (e.g. `["Remote - US", "Montreal, QC, Canada"]` or Amazon city + virtual)** -> Mitigated by per-token matching, strict standalone-only remote token inference, and Amazon only emitting `"remote"` when all locations are virtual or `location_type` is virtual.
- **Hybrid postings masquerading as remote** -> Mitigated by rejecting `_NON_REMOTE_TOKEN_RE` tokens and honoring `workplace_type in {"hybrid", "onsite"}` over standalone `"Remote"` tokens.
- **Existing Workday jobs missing `remoteType` in summary rows** -> Mitigated by persisting `jobs.workplace_type` and reusing it on placeholder summary rows in `run_expedition()`.
- **Existing user DBs won't automatically receive `remote_canada` or `remote_us`** -> Intentional to respect user deletions/customizations; mitigated by the prominent one-click `Add Remote - Canada` and `Add Remote - US` preset buttons in both Web and Apple UIs.
- **Previously `filtered_location` jobs stay filtered after enabling `remote_canada`** -> Documented as out-of-scope for synchronous territory saves; they automatically re-evaluate on the next expedition run.

## Migration Plan

1. Run Alembic migration `0007_remote_territories` (`alembic -c backend/alembic.ini upgrade head`), adding nullable `jobs.workplace_type` and `territories.remote_only` (server default `false`/`0`).
2. Deploy updated backend, OpenAPI schema, Web bundle, and Apple generated DTOs.
3. Existing users click **Add Remote - Canada** and/or **Add Remote - US** in Territories (Web or Apple) and save, then run an expedition to capture remote postings.
4. Rollback: Run `alembic downgrade 0006_dossier_experience_guardrails` (safely drops `jobs.workplace_type` and `territories.remote_only` via `batch_alter_table`).
