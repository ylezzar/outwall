# territory-salary-filtering Specification

## Purpose

Deterministically filter ingested postings by target territories, excluded role/seniority keywords, positive technical signal, and regional tax/CoL-adjusted minimum base salary floors before AI scoring.

## Requirements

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

#### Scenario: Inline remote and US location variants match remote_us
- **WHEN** a posting carries any of `"Remote - US"`, `"US Remote"`, `"United States (Remote)"`, `"Remote - USA"`, `"Remote - U.S."`, `"Remote (US/Canada)"`, `"Remote - North America (US only)"`, or `"Virtual Location - United States"`
- **THEN** it MUST match `remote_us` (`remote_only == true`, `country == "US"`), and `"Remote (US/Canada)"` MUST match both `remote_canada` and `remote_us`

#### Scenario: Structured workplace_type remote or standalone Remote token matches US location
- **WHEN** a posting lists `locations: ["United States"]` with `workplace_type == "remote"`, or `locations: ["Remote", "USA"]` with `workplace_type == None`
- **THEN** it MUST match `remote_us`; hybrid or on-site US postings and non-US remote postings (`"Remote - Canada"`, `"Toronto, ON, Canada (Remote)"`) MUST NOT match `remote_us`

#### Scenario: Priority tie-breaking selects regional US territory before remote_us
- **WHEN** a posting lists `"New York, NY, USA (Remote)"` and `new_york` has lower `priority` number than `remote_us`
- **THEN** `matched_territory` MUST be `new_york` and `matched_territories` MUST be `["new_york", "remote_us"]`

#### Scenario: Mixed US and Canada tokens do not leak across remote territories
- **WHEN** a posting lists `["Remote - US", "Montreal, QC, Canada"]` with `workplace_type == None`
- **THEN** it MUST match `remote_us` only and MUST NOT match `remote_canada`

### Requirement: Boundary-Aware Title Exclusions and Weighted Keyword Pre-Scoring
The system SHALL reject postings matching excluded title/team keywords and rank survivors by weighted positive keywords, applying a configurable minimum pre-score threshold for broad portals.

#### Scenario: Excluded title keywords use word boundaries
- **WHEN** a job title is `"Senior Network Management Engineer"`
- **THEN** the excluded keyword `"manager"` MUST NOT filter out the posting

#### Scenario: Special symbol keywords match with version suffixes
- **WHEN** a job title or description contains `"C++17"` or `"C/C++"`
- **THEN** the positive keyword `"c++"` MUST match and contribute its configured weight to `pre_score`

### Requirement: Multi-Format Salary Extraction and Floor Evaluation
The system SHALL extract annual base salary ranges across US and Canadian formatting styles and evaluate them against the matched territory's `min_base_salary` using configurable currency parity (`usd_to_cad`).

#### Scenario: Apple "between $X and $Y" and NVIDIA suffix-currency formats parse both bounds
- **WHEN** a job description contains `"between $150,400 and $277,600"` or `"157,500 USD – 299,000 USD"`
- **THEN** `extract_salary` MUST return both `salary_min` and `salary_max` with `salary_currency = "USD"`

#### Scenario: Hourly rates and non-salary figures are ignored
- **WHEN** a job description mentions `"$55/hr - $75/hr"` or `"$400,000,000 in revenue"`
- **THEN** `extract_salary` MUST ignore those values and return `unlisted` unless a valid annual base salary is present

#### Scenario: Salary floor policy preserves straddling and unlisted salaries
- **WHEN** the matched territory floor is `USD $165,000`
- **THEN** `$110,000 - $130,000` MUST be rejected as `below_floor`, `$150,400 - $277,600` MUST be kept as `straddles_floor`, `$184,700 - $324,800` MUST be kept as `meets_floor`, and missing salary MUST be kept as `unlisted`
