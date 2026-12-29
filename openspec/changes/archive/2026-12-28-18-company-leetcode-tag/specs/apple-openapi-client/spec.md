# Spec Delta

## ADDED Requirements

### Requirement: OpenAPI Swift LeetCode Field and Query Encoding
The generated Swift 6 OpenAPI contract SHALL expose `requiresLeetcode` on `CompanyCreate`, `CompanyUpdate`, `CompanyResponse`, `JobSummaryResponse`, and `JobDetailResponse` matching `docs/openapi.json` without drift, and `OutwallAPIClient.listJobs` SHALL encode `JobListQuery.requiresLeetcode` as `requires_leetcode=true` or `requires_leetcode=false`.

#### Scenario: Regenerated Swift DTOs decode and encode requires_leetcode with zero drift
- **WHEN** `make apple-types-check` runs against `docs/openapi.json` and offline tests decode recorded JSON fixtures for companies and jobs
- **THEN** generated Swift sources MUST match committed files byte-for-byte, compile cleanly under Swift 6 strict concurrency, and decode `requires_leetcode` accurately into `requiresLeetcode: Bool`

#### Scenario: listJobs encodes requires_leetcode query parameter deterministically
- **WHEN** a caller invokes `OutwallAPIClient.listJobs` with `JobListQuery(requiresLeetcode: false)`, `JobListQuery(requiresLeetcode: true)`, and `JobListQuery(requiresLeetcode: nil)`
- **THEN** the issued HTTP request MUST include `requires_leetcode=false`, `requires_leetcode=true`, or omit `requires_leetcode` respectively, verified offline over a mocked transport
