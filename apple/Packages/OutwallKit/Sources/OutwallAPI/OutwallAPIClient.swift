import Foundation

/// Query parameters for `GET /api/v1/jobs`.
public struct JobListQuery: Sendable, Equatable {
    public var triageStatus: String?
    public var flare: String?
    public var landingOdds: String?
    public var salaryStatus: String?
    public var workplaceType: String?
    public var requiresLeetcode: Bool?
    public var companyId: String?
    public var territoryId: String?
    public var minPreScore: Int?
    public var search: String?
    public var limit: Int
    public var offset: Int

    public init(
        triageStatus: String? = nil,
        flare: String? = nil,
        landingOdds: String? = nil,
        salaryStatus: String? = nil,
        workplaceType: String? = nil,
        requiresLeetcode: Bool? = nil,
        companyId: String? = nil,
        territoryId: String? = nil,
        minPreScore: Int? = nil,
        search: String? = nil,
        limit: Int = 50,
        offset: Int = 0
    ) {
        self.triageStatus = triageStatus
        self.flare = flare
        self.landingOdds = landingOdds
        self.salaryStatus = salaryStatus
        self.workplaceType = workplaceType
        self.requiresLeetcode = requiresLeetcode
        self.companyId = companyId
        self.territoryId = territoryId
        self.minPreScore = minPreScore
        self.search = search
        self.limit = limit
        self.offset = offset
    }
}

/// Protocol abstraction for `OutwallAPIClient` to support test doubles cleanly.
public protocol OutwallAPIClientProtocol: Sendable {
    func updateConfiguration(baseURL: URL, bearerToken: String?) async
    func health() async throws -> HealthResponse
    func listJobs(query: JobListQuery) async throws -> JobListResponse
    func getJob(id: String) async throws -> JobDetailResponse
    func updateJobStatus(id: String, request: JobStatusUpdateRequest) async throws -> JobDetailResponse
    func launchExpedition(_ request: ExpeditionCreateRequest) async throws -> ExpeditionResponse
    func listExpeditions(limit: Int) async throws -> [ExpeditionResponse]
    func scoreExpedition(id: String, request: ExpeditionScoreRequest) async throws -> ExpeditionScoreResponse
    func listCompanies(enabled: Bool?) async throws -> [CompanyResponse]
    func createCompany(_ request: CompanyCreate) async throws -> CompanyResponse
    func updateCompany(id: String, request: CompanyUpdate) async throws -> CompanyResponse
    func deleteCompany(id: String) async throws
    func checkCompanies(companyIds: [String]?) async throws -> CompanyCheckResponse
    func listTerritories() async throws -> [TerritoryResponse]
    func replaceTerritories(_ request: TerritoryBulkUpdateRequest) async throws -> [TerritoryResponse]
    func getDossier() async throws -> DossierResponse
    func putDossier(_ request: DossierUpsertRequest) async throws -> DossierResponse
    func patchDossier(_ request: DossierAppendRequest) async throws -> DossierResponse
    func importDossierYAML(_ yamlContent: String) async throws -> DossierResponse
    func getDossierYAMLExport() async throws -> DossierYamlExportResponse
    func getScoringQueue() async throws -> ScoringQueueStatusResponse
    func scoreAllPending() async throws -> ScoreAllResponse
    func pauseScoringQueue() async throws -> ScoringQueueStatusResponse
    func resumeScoringQueue(resetCooldown: Bool) async throws -> ScoringQueueStatusResponse
    func retryFailedScoringQueue() async throws -> ScoringQueueRetryResponse
    func getSchedule() async throws -> ScheduleResponse
    func updateSchedule(_ request: ScheduleUpdateRequest) async throws -> ScheduleResponse
    func sendTestNotification() async throws -> TestNotificationResponse
    func createTailorSession(jobId: String, request: TailorSessionCreateRequest) async throws -> TailorSessionResponse
    func listTailorSessions(jobId: String) async throws -> [TailorSessionResponse]
    func getTailorSession(sessionId: String) async throws -> TailorSessionResponse
    func confirmTailorSession(sessionId: String, request: TailorSessionConfirmRequest) async throws -> TailorSessionResponse
    func downloadTailorSessionPDF(sessionId: String, download: Bool) async throws -> Data
}

/// Actor-isolated REST client wired to Outwall's frozen `docs/openapi.json` contract.
public actor OutwallAPIClient: OutwallAPIClientProtocol {
    private var baseURL: URL
    private var bearerToken: String?
    private let transport: any HTTPTransport

    public init(
        baseURL: URL,
        bearerToken: String? = nil,
        transport: any HTTPTransport = URLSessionTransport()
    ) {
        self.baseURL = baseURL
        self.bearerToken = bearerToken
        self.transport = transport
    }

    public func updateConfiguration(baseURL: URL, bearerToken: String?) {
        self.baseURL = baseURL
        self.bearerToken = bearerToken
    }

    public func health() async throws -> HealthResponse {
        try await send(method: "GET", path: "/health")
    }

    public func listJobs(query: JobListQuery = JobListQuery()) async throws -> JobListResponse {
        var items: [URLQueryItem] = []
        if let triageStatus = query.triageStatus, !triageStatus.isEmpty {
            items.append(URLQueryItem(name: "triage_status", value: triageStatus))
        }
        if let flare = query.flare, !flare.isEmpty {
            items.append(URLQueryItem(name: "flare", value: flare))
        }
        if let landingOdds = query.landingOdds, !landingOdds.isEmpty {
            items.append(URLQueryItem(name: "landing_odds", value: landingOdds))
        }
        if let salaryStatus = query.salaryStatus, !salaryStatus.isEmpty {
            items.append(URLQueryItem(name: "salary_status", value: salaryStatus))
        }
        if let workplaceType = query.workplaceType, !workplaceType.isEmpty {
            items.append(URLQueryItem(name: "workplace_type", value: workplaceType))
        }
        if let requiresLeetcode = query.requiresLeetcode {
            items.append(URLQueryItem(name: "requires_leetcode", value: requiresLeetcode ? "true" : "false"))
        }
        if let companyId = query.companyId, !companyId.isEmpty {
            items.append(URLQueryItem(name: "company_id", value: companyId))
        }
        if let territoryId = query.territoryId, !territoryId.isEmpty {
            items.append(URLQueryItem(name: "territory_id", value: territoryId))
        }
        if let minPreScore = query.minPreScore {
            items.append(URLQueryItem(name: "min_pre_score", value: String(minPreScore)))
        }
        if let search = query.search?.trimmingCharacters(in: .whitespacesAndNewlines), !search.isEmpty {
            items.append(URLQueryItem(name: "search", value: search))
        }
        items.append(URLQueryItem(name: "limit", value: String(query.limit)))
        items.append(URLQueryItem(name: "offset", value: String(query.offset)))
        return try await send(method: "GET", path: "/api/v1/jobs", queryItems: items)
    }

    public func getJob(id: String) async throws -> JobDetailResponse {
        let encoded = encodePathSegment(id)
        return try await send(method: "GET", path: "/api/v1/jobs/\(encoded)")
    }

    public func updateJobStatus(
        id: String,
        request: JobStatusUpdateRequest
    ) async throws -> JobDetailResponse {
        let encoded = encodePathSegment(id)
        return try await send(method: "PATCH", path: "/api/v1/jobs/\(encoded)/status", body: request)
    }

    public func launchExpedition(_ request: ExpeditionCreateRequest) async throws -> ExpeditionResponse {
        try await send(method: "POST", path: "/api/v1/expeditions", body: request)
    }

    public func listExpeditions(limit: Int = 20) async throws -> [ExpeditionResponse] {
        try await send(
            method: "GET",
            path: "/api/v1/expeditions",
            queryItems: [URLQueryItem(name: "limit", value: String(limit))]
        )
    }

    public func scoreExpedition(
        id: String,
        request: ExpeditionScoreRequest = ExpeditionScoreRequest()
    ) async throws -> ExpeditionScoreResponse {
        let encoded = encodePathSegment(id)
        return try await send(method: "POST", path: "/api/v1/expeditions/\(encoded)/score", body: request)
    }

    public func listCompanies(enabled: Bool? = nil) async throws -> [CompanyResponse] {
        var queryItems: [URLQueryItem] = []
        if let enabled {
            queryItems.append(URLQueryItem(name: "enabled", value: enabled ? "true" : "false"))
        }
        return try await send(method: "GET", path: "/api/v1/companies", queryItems: queryItems)
    }

    public func createCompany(_ request: CompanyCreate) async throws -> CompanyResponse {
        try await send(method: "POST", path: "/api/v1/companies", body: request)
    }

    public func updateCompany(id: String, request: CompanyUpdate) async throws -> CompanyResponse {
        let encoded = encodePathSegment(id)
        return try await send(method: "PATCH", path: "/api/v1/companies/\(encoded)", body: request)
    }

    public func deleteCompany(id: String) async throws {
        let encoded = encodePathSegment(id)
        _ = try await executeRaw(
            method: "DELETE",
            path: "/api/v1/companies/\(encoded)",
            queryItems: [],
            bodyData: nil,
            accept: "application/json"
        )
    }

    public func checkCompanies(companyIds: [String]? = nil) async throws -> CompanyCheckResponse {
        try await send(
            method: "POST",
            path: "/api/v1/companies/check",
            body: CompanyCheckRequest(companyIds: companyIds)
        )
    }

    public func listTerritories() async throws -> [TerritoryResponse] {
        try await send(method: "GET", path: "/api/v1/territories")
    }

    public func replaceTerritories(_ request: TerritoryBulkUpdateRequest) async throws -> [TerritoryResponse] {
        try await send(method: "PUT", path: "/api/v1/territories", body: request)
    }

    public func getDossier() async throws -> DossierResponse {
        try await send(method: "GET", path: "/api/v1/dossier")
    }

    public func putDossier(_ request: DossierUpsertRequest) async throws -> DossierResponse {
        try await send(method: "PUT", path: "/api/v1/dossier", body: request)
    }

    public func patchDossier(_ request: DossierAppendRequest) async throws -> DossierResponse {
        try await send(method: "PATCH", path: "/api/v1/dossier", body: request)
    }

    public func importDossierYAML(_ yamlContent: String) async throws -> DossierResponse {
        try await send(
            method: "POST",
            path: "/api/v1/dossier/import-yaml",
            body: DossierYamlImportRequest(yamlContent: yamlContent)
        )
    }

    public func getDossierYAMLExport() async throws -> DossierYamlExportResponse {
        try await send(method: "GET", path: "/api/v1/dossier/export-yaml")
    }

    public func getScoringQueue() async throws -> ScoringQueueStatusResponse {
        try await send(method: "GET", path: "/api/v1/scoring/queue")
    }

    public func scoreAllPending() async throws -> ScoreAllResponse {
        try await send(method: "POST", path: "/api/v1/scoring/score-all")
    }

    public func pauseScoringQueue() async throws -> ScoringQueueStatusResponse {
        try await send(method: "POST", path: "/api/v1/scoring/queue/pause")
    }

    public func resumeScoringQueue(resetCooldown: Bool = false) async throws -> ScoringQueueStatusResponse {
        try await send(
            method: "POST",
            path: "/api/v1/scoring/queue/resume",
            body: ScoringQueueResumeRequest(resetCooldown: resetCooldown)
        )
    }

    public func retryFailedScoringQueue() async throws -> ScoringQueueRetryResponse {
        try await send(method: "POST", path: "/api/v1/scoring/queue/retry-failed")
    }

    public func getSchedule() async throws -> ScheduleResponse {
        try await send(method: "GET", path: "/api/v1/schedule")
    }

    public func updateSchedule(_ request: ScheduleUpdateRequest) async throws -> ScheduleResponse {
        try await send(method: "PUT", path: "/api/v1/schedule", body: request)
    }

    public func sendTestNotification() async throws -> TestNotificationResponse {
        try await send(method: "POST", path: "/api/v1/notifications/test")
    }

    public func createTailorSession(
        jobId: String,
        request: TailorSessionCreateRequest = TailorSessionCreateRequest()
    ) async throws -> TailorSessionResponse {
        let encoded = encodePathSegment(jobId)
        return try await send(method: "POST", path: "/api/v1/jobs/\(encoded)/tailor/sessions", body: request)
    }

    public func listTailorSessions(jobId: String) async throws -> [TailorSessionResponse] {
        let encoded = encodePathSegment(jobId)
        return try await send(method: "GET", path: "/api/v1/jobs/\(encoded)/tailor/sessions")
    }

    public func getTailorSession(sessionId: String) async throws -> TailorSessionResponse {
        let encoded = encodePathSegment(sessionId)
        return try await send(method: "GET", path: "/api/v1/tailor/sessions/\(encoded)")
    }

    public func confirmTailorSession(
        sessionId: String,
        request: TailorSessionConfirmRequest
    ) async throws -> TailorSessionResponse {
        let encoded = encodePathSegment(sessionId)
        return try await send(method: "POST", path: "/api/v1/tailor/sessions/\(encoded)/confirm", body: request)
    }

    public func downloadTailorSessionPDF(sessionId: String, download: Bool = false) async throws -> Data {
        let encoded = encodePathSegment(sessionId)
        let response = try await executeRaw(
            method: "GET",
            path: "/api/v1/tailor/sessions/\(encoded)/pdf",
            queryItems: [URLQueryItem(name: "download", value: download ? "true" : "false")],
            bodyData: nil,
            accept: "application/pdf"
        )
        return response.body
    }

    private func send<Response: Decodable>(
        method: String,
        path: String,
        queryItems: [URLQueryItem] = []
    ) async throws -> Response {
        try await sendRaw(method: method, path: path, queryItems: queryItems, bodyData: nil)
    }

    private func send<Body: Encodable, Response: Decodable>(
        method: String,
        path: String,
        queryItems: [URLQueryItem] = [],
        body: Body
    ) async throws -> Response {
        let encoder = OutwallJSONCoding.makeEncoder()
        let bodyData: Data
        do {
            bodyData = try encoder.encode(body)
        } catch {
            throw OutwallAPIError.decodingError("Failed to encode request body: \(error.localizedDescription)")
        }
        return try await sendRaw(method: method, path: path, queryItems: queryItems, bodyData: bodyData)
    }

    private func sendRaw<Response: Decodable>(
        method: String,
        path: String,
        queryItems: [URLQueryItem],
        bodyData: Data?
    ) async throws -> Response {
        let response = try await executeRaw(
            method: method,
            path: path,
            queryItems: queryItems,
            bodyData: bodyData,
            accept: "application/json"
        )
        let decoder = OutwallJSONCoding.makeDecoder()
        do {
            return try decoder.decode(Response.self, from: response.body)
        } catch {
            throw OutwallAPIError.decodingError("\(error)")
        }
    }

    private func executeRaw(
        method: String,
        path: String,
        queryItems: [URLQueryItem],
        bodyData: Data?,
        accept: String
    ) async throws -> HTTPResponse {
        let url = try buildURL(path: path, queryItems: queryItems)
        var headers: [String: String] = ["Accept": accept]
        if bodyData != nil {
            headers["Content-Type"] = "application/json"
        }
        if let token = bearerToken?.trimmingCharacters(in: .whitespacesAndNewlines), !token.isEmpty {
            headers["Authorization"] = "Bearer \(token)"
        }

        let request = HTTPRequest(method: method, url: url, headers: headers, body: bodyData)
        let response: HTTPResponse
        do {
            response = try await transport.send(request)
        } catch let error as OutwallAPIError {
            throw error
        } catch {
            throw OutwallAPIError.transportError(error.localizedDescription)
        }

        guard (200...299).contains(response.statusCode) else {
            let detail = OutwallAPIError.extractDetail(from: response.body, fallbackStatus: response.statusCode)
            throw OutwallAPIError.httpError(statusCode: response.statusCode, detail: detail)
        }

        return response
    }

    private func buildURL(path: String, queryItems: [URLQueryItem]) throws -> URL {
        guard var components = URLComponents(url: baseURL, resolvingAgainstBaseURL: false) else {
            throw OutwallAPIError.invalidURL(baseURL.absoluteString)
        }
        let basePath = components.path.hasSuffix("/") ? String(components.path.dropLast()) : components.path
        let normalizedPath = path.hasPrefix("/") ? path : "/\(path)"
        components.path = basePath + normalizedPath
        if !queryItems.isEmpty {
            components.queryItems = queryItems
        }
        guard let url = components.url else {
            throw OutwallAPIError.invalidURL(baseURL.absoluteString + normalizedPath)
        }
        return url
    }

    private func encodePathSegment(_ segment: String) -> String {
        segment.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? segment
    }
}
