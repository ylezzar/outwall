# Spec Delta

## Purpose

Extend deterministic territory matching to support `remote_only` target regions paired with normalized `workplace_type` metadata and strict false-positive guardrails.

## MODIFIED Requirements

### Requirement: Target Territory Matching and Disambiguation
The system SHALL match job locations against user-configured `territories` ordered by priority, accurately disambiguating identically named cities across regions and honoring per-territory `remote_only` constraints when `workplace_type` context is supplied.

#### Scenario: Vancouver BC vs Vancouver WA disambiguation
- **WHEN** a posting lists location `"Vancouver, BC, Canada"` and another lists `"Vancouver, WA, USA"`
- **THEN** the former MUST match `vancouver_bc` and the latter MUST match `washington_us`

#### Scenario: Washington DC is excluded from Washington State
- **WHEN** a posting lists location `"Washington, DC"`
- **THEN** it MUST NOT match `washington_us`

#### Scenario: Multi-location placeholder resolution (Workday)
- **WHEN** a Workday summary row reports `"3 Locations"` and passes title/keyword filters
- **THEN** the pipeline MUST defer final territory rejection until `fetch_detail` resolves `additionalLocations`, and reject as `filtered_location` only if none match a target territory

#### Scenario: Non-remote territories preserve exact existing behavior
- **WHEN** a territory has `remote_only == false`
- **THEN** `match_territories` MUST evaluate its patterns, `exclude_patterns`, `ambiguous_city`, and `state_abbrev` identically regardless of `workplace_type`

## ADDED Requirements

### Requirement: Remote-Only Territory Matching and False-Positive Guardrails
When a territory has `remote_only == true`, `match_territories` SHALL match a posting only if a single location token satisfies the territory's geographic rules, contains no non-remote cues (`hybrid`, `on-site`, `onsite`, `in-office`, `in person`), and either carries an explicit remote cue (`remote`, `virtual`, `work from home`, `wfh`, `home office`, `telecommute`, `telework`, `distributed`) or inherits job-level remote context (`workplace_type == "remote"` or a standalone unqualified `"Remote"`/`"Virtual"`/`"WFH"` token while `workplace_type` is not `"hybrid"` or `"onsite"`).

#### Scenario: Inline remote and Canada location variants match remote_canada
- **WHEN** a posting carries any of `"Remote - Canada"`, `"Canada (Remote)"`, `"Remote (US/Canada)"`, `"Remote - North America (US & Canada)"`, `"Remote, Ontario, Canada"`, `"Remote - CAN"`, or `"Virtual Location - Canada"`
- **THEN** it MUST match `remote_canada` (`remote_only == true`, `country == "CA"`)

#### Scenario: Structured workplace_type remote or standalone Remote token matches Canada location
- **WHEN** a posting lists `locations: ["Canada"]` with `workplace_type == "remote"`, or `locations: ["Remote", "Canada"]` with `workplace_type == None`
- **THEN** it MUST match `remote_canada`

#### Scenario: On-site and hybrid Canada postings are rejected by remote_only territory
- **WHEN** a posting lists `"Montreal, QC, Canada"` (with `workplace_type == None` or `"onsite"`), `"Hybrid - Canada"`, or `["Canada"]` with `workplace_type == "hybrid"`
- **THEN** it MUST NOT match `remote_canada`

#### Scenario: Mixed multi-location tokens do not leak remote status across tokens
- **WHEN** a posting lists `["Remote - US", "Montreal, QC, Canada"]` with `workplace_type == None`
- **THEN** it MUST NOT match `remote_canada` because neither individual token satisfies both the remote cue and the Canadian geography

#### Scenario: California CA and lowercase English prose "can" do not false-match remote_canada
- **WHEN** a posting lists `"Remote - CA"` (California) or `"Remote (Candidates can be based in US)"`
- **THEN** it MUST NOT match `remote_canada` because ISO-3 `"CAN"` matching MUST be case-sensitive and `"CA"` MUST NOT match as a state abbreviation for a country-wide `remote_canada` territory

#### Scenario: Priority tie-breaking selects regional city territory before remote_canada
- **WHEN** a posting lists `"Toronto, ON, Canada (Remote)"` and `toronto_on` has lower `priority` number than `remote_canada`
- **THEN** `matched_territory` MUST be `toronto_on` and `matched_territories` MUST be `["toronto_on", "remote_canada"]`
