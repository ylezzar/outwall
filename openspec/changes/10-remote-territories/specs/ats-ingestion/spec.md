# Spec Delta

## Purpose

Normalize structured workplace-type metadata (`remote`, `hybrid`, `onsite`, or `null`) across supported public ATS connectors, persist it on the shared `jobs` catalog, and preserve it during cached detail reuse.

## ADDED Requirements

### Requirement: Structured Workplace Type Normalization Across ATS Connectors
All supported public ATS connectors SHALL populate `NormalizedJob.workplace_type` with canonical values `"remote"`, `"hybrid"`, `"onsite"`, or `None` derived strictly from structured ATS fields, and expedition ingestion SHALL persist and reuse `jobs.workplace_type` without promoting mixed on-site and remote postings to `"remote"`.

#### Scenario: Ashby normalizes workplaceType and isRemote flags
- **WHEN** an Ashby posting specifies `workplaceType: "Remote"` or `isRemote: true` (without a contradicting `"Hybrid"`/`"OnSite"` value), or specifies `workplaceType: "Hybrid"` or `"OnSite"`
- **THEN** `AshbyConnector` MUST emit `workplace_type == "remote"`, `"hybrid"`, or `"onsite"` respectively, and `None` when neither field is present

#### Scenario: Lever normalizes workplaceType values
- **WHEN** a Lever posting includes `workplaceType` equal to `"remote"`, `"hybrid"`, or `"onsite"` (case-insensitive)
- **THEN** `LeverConnector` MUST emit the matching canonical `workplace_type`, and `None` for `"unspecified"` or missing values

#### Scenario: SmartRecruiters normalizes location remote and hybrid flags in list and detail
- **WHEN** a SmartRecruiters list or detail payload includes `location.remote: true` (and not `location.hybrid: true`) or `location.hybrid: true`
- **THEN** `SmartRecruitersConnector` MUST emit `workplace_type == "remote"` or `"hybrid"` respectively, and preserve or refine the value during `fetch_detail`

#### Scenario: Workday normalizes remoteType in list and detail and preserves cached values
- **WHEN** a Workday posting reports `remoteType` matching `"Remote"`, `"Hybrid"`, or `"On-Site"` / `"Onsite"` in list or detail responses, and a subsequent expedition reuses persisted job detail for a placeholder summary row
- **THEN** `WorkdayConnector` MUST emit the matching canonical `workplace_type`, and `run_expedition` MUST preserve the persisted `jobs.workplace_type` when the incoming summary omits it

#### Scenario: Apple normalizes homeOffice flag in list and detail
- **WHEN** an Apple Jobs search or detail response sets `homeOffice: true`
- **THEN** `AppleConnector` MUST emit `workplace_type == "remote"`, leaving `homeOffice: false` or omitted as `None` (unless a contradicting structured field is present)

#### Scenario: Amazon normalizes virtual-only postings without promoting mixed locations
- **WHEN** an Amazon Jobs posting has `location_type == "virtual"` or every location entry is explicitly virtual, versus a posting mixing an on-site city and a virtual location
- **THEN** `AmazonConnector` MUST emit `workplace_type == "remote"` for virtual-only postings and MUST NOT emit `workplace_type == "remote"` for mixed on-site + virtual postings

#### Scenario: Greenhouse leaves workplace_type unset without structured metadata
- **WHEN** a Greenhouse posting payload contains no structured remote/hybrid/onsite metadata field
- **THEN** `GreenhouseConnector` MUST emit `workplace_type == None` so downstream filtering relies solely on explicit location tokens
