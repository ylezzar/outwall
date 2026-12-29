# apple-openapi-client Specification

## Purpose

Provide a deterministic Swift 6 OpenAPI 3.1 contract layer and configurable HTTP client under `apple/` so macOS and iOS views communicate with any self-hosted Outwall server against the frozen `docs/openapi.json` specification without drift.

## Requirements

### Requirement: OpenAPI 3.1 Swift Contract Codegen and Drift Verification
The Apple client SHALL generate Swift `Sendable` and `Codable` request, response, and operation types directly from `docs/openapi.json` without hand-written duplicate API DTOs, and SHALL provide a drift check that fails if generated Swift sources differ from `docs/openapi.json`.

#### Scenario: Generated Swift contract matches docs/openapi.json without drift
- **WHEN** a developer or CI job runs the Apple OpenAPI drift check against `docs/openapi.json`
- **THEN** the generated Swift contract MUST compile cleanly under Swift 6 strict concurrency and match the committed generated files byte-for-byte

#### Scenario: OpenAPI 3.1 nullable schemas decode cleanly from recorded JSON fixtures
- **WHEN** recorded JSON payloads conforming to `HealthResponse`, `JobListResponse`, `JobDetailResponse`, `ExpeditionResponse`, `ScoringQueueStatusResponse`, and `ScheduleResponse` are decoded with ISO-8601 fractional-second timestamps and `null` optional fields
- **THEN** every field MUST decode into its corresponding Swift type or `nil` without failing or silently dropping required fields

### Requirement: Configurable Server Profile and URL Validation
The Apple client SHALL support configuring and persisting an Outwall server URL for `localhost`, Tailscale MagicDNS/CGNAT IP, or self-hosted VPS hosts, normalizing trailing slashes, rejecting invalid schemes, warning on non-local cleartext HTTP, and storing optional reverse-proxy bearer tokens in the Apple Keychain.

#### Scenario: Server presets normalize localhost, Tailscale, and VPS URLs
- **WHEN** a user enters `http://localhost:8000/`, `http://100.64.10.12:8000`, `https://outwall.tailnet.ts.net/`, or `https://jobs.example.com/`
- **THEN** the client MUST validate the `http` or `https` scheme, strip trailing slashes, allow localhost and Tailscale (`100.64.0.0/10` or `.ts.net`) without insecure-transport warnings, and display a cleartext warning for non-local `http://` VPS hosts

#### Scenario: Invalid URLs are rejected and proxy tokens remain in Keychain
- **WHEN** a user submits an empty string, malformed host, or `ftp://` URL, or saves a reverse-proxy bearer token
- **THEN** invalid URLs MUST be rejected with an actionable validation error before issuing any request, and bearer tokens MUST be written to the Keychain secret store rather than plain user defaults

#### Scenario: Connection verification calls GET /health and reports server state
- **WHEN** the user triggers `"Test Connection"` against a configured server URL
- **THEN** the client MUST call `GET /health` (attaching the Keychain bearer token if present) and surface `status`, `database`, `default_user_id`, `worker_status`, and `scheduler_status`

### Requirement: Typed Async REST Client and Structured Error Handling
The REST client SHALL execute all Apple client operations against the frozen `docs/openapi.json` endpoints over an injectable transport so production calls use `URLSession` and automated tests run 100% offline with recorded fixtures, surfacing structured HTTP and transport errors.

#### Scenario: Client covers required frozen Outwall endpoints over mocked transport
- **WHEN** automated tests exercise `GET /health`, `GET/POST /api/v1/jobs`, `GET /api/v1/jobs/{job_id}`, `PATCH /api/v1/jobs/{job_id}/status`, `POST/GET /api/v1/expeditions`, `POST /api/v1/expeditions/{id}/score`, `GET/POST/PATCH/DELETE /api/v1/companies`, `POST /api/v1/companies/check`, `GET/PUT /api/v1/territories`, `GET/PUT/PATCH /api/v1/dossier`, `POST /api/v1/dossier/import-yaml`, `GET/POST /api/v1/scoring/queue*`, `GET/PUT /api/v1/schedule`, `POST /api/v1/notifications/test`, and `/api/v1/**/tailor/sessions*` (including PDF download)
- **THEN** each call MUST issue the exact HTTP method, path, query parameters, and JSON/PDF body declared in `docs/openapi.json` with zero live network calls

#### Scenario: HTTP error responses surface structured status code and detail message
- **WHEN** any Outwall endpoint returns HTTP `400`, `404`, `422`, or `500` JSON or the transport encounters an unreachable host or timeout
- **THEN** the client MUST throw a structured error containing the HTTP status code and parsed `detail` message (or connectivity description) without crashing

### Requirement: OpenAPI Swift LeetCode Field and Query Encoding
The generated Swift 6 OpenAPI contract SHALL expose `requiresLeetcode` on `CompanyCreate`, `CompanyUpdate`, `CompanyResponse`, `JobSummaryResponse`, and `JobDetailResponse` matching `docs/openapi.json` without drift, and `OutwallAPIClient.listJobs` SHALL encode `JobListQuery.requiresLeetcode` as `requires_leetcode=true` or `requires_leetcode=false`.

#### Scenario: Regenerated Swift DTOs decode and encode requires_leetcode with zero drift
- **WHEN** `make apple-types-check` runs against `docs/openapi.json` and offline tests decode recorded JSON fixtures for companies and jobs
- **THEN** generated Swift sources MUST match committed files byte-for-byte, compile cleanly under Swift 6 strict concurrency, and decode `requires_leetcode` accurately into `requiresLeetcode: Bool`

#### Scenario: listJobs encodes requires_leetcode query parameter deterministically
- **WHEN** a caller invokes `OutwallAPIClient.listJobs` with `JobListQuery(requiresLeetcode: false)`, `JobListQuery(requiresLeetcode: true)`, and `JobListQuery(requiresLeetcode: nil)`
- **THEN** the issued HTTP request MUST include `requires_leetcode=false`, `requires_leetcode=true`, or omit `requires_leetcode` respectively, verified offline over a mocked transport
