# territory-salary-filtering Specification

## Purpose

Deterministically filter ingested postings by target territories, excluded role/seniority keywords, positive technical signal, and regional tax/CoL-adjusted minimum base salary floors before AI scoring.

## Requirements

### Requirement: Target Territory Matching and Disambiguation
The system SHALL match job locations against user-configured `territories` ordered by priority, accurately disambiguating identically named cities across regions.

#### Scenario: Vancouver BC vs Vancouver WA disambiguation
- **WHEN** a posting lists location `"Vancouver, BC, Canada"` and another lists `"Vancouver, WA, USA"`
- **THEN** the former MUST match `vancouver_bc` and the latter MUST match `washington_us`

#### Scenario: Washington DC is excluded from Washington State
- **WHEN** a posting lists location `"Washington, DC"`
- **THEN** it MUST NOT match `washington_us`

#### Scenario: Multi-location placeholder resolution (Workday)
- **WHEN** a Workday summary row reports `"3 Locations"` and passes title/keyword filters
- **THEN** the pipeline MUST defer final territory rejection until `fetch_detail` resolves `additionalLocations`, and reject as `filtered_location` only if none match a target territory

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
