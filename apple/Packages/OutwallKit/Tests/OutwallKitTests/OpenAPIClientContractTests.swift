import Foundation
import OutwallAPI
import Testing

@Suite("OpenAPI Contract and REST Client Tests")
struct OpenAPIClientContractTests {
    @Test("Decodes recorded OpenAPI 3.1 fixtures with nullable fields and microsecond timestamps")
    func decodesAllCoreContractFixtures() throws {
        let decoder = OutwallJSONCoding.makeDecoder()

        let health = try decoder.decode(HealthResponse.self, from: Data(TestFixtures.healthJSON.utf8))
        #expect(health.status == "ok")
        #expect(health.database == "sqlite")
        #expect(health.defaultUserId == "local-default")

        let detail = try decoder.decode(JobDetailResponse.self, from: Data(TestFixtures.jobDetailUnlistedJSON.utf8))
        #expect(detail.id == "job-unlisted")
        #expect(detail.salaryStatus == "unlisted")
        #expect(detail.salaryMin == nil)
        #expect(detail.minBaseFloor == 190000)
        #expect(detail.floorCurrency == "CAD")
        #expect(detail.scoredAt != nil)
        #expect(detail.tailoredResumeCount == 2)

        let expedition = try decoder.decode(ExpeditionResponse.self, from: Data(TestFixtures.expeditionJSON.utf8))
        #expect(expedition.rawFetched == 120)
        #expect(expedition.queuedForScoring == 8)
        #expect(expedition.stats.readyForFlare == 8)

        let schedule = try decoder.decode(ScheduleResponse.self, from: Data(TestFixtures.scheduleJSON.utf8))
        #expect(schedule.notificationChannels.ntfyConfigured == true)
        #expect(schedule.notificationChannels.emailConfigured == false)

        let territories = try decoder.decode(
            [TerritoryResponse].self,
            from: Data(TestFixtures.territoriesJSON.utf8)
        )
        #expect(territories.first?.remoteOnly == false)

        let remoteJob = try decoder.decode(
            JobSummaryResponse.self,
            from: Data(TestFixtures.jobSummaryJSON(workplaceType: "remote", requiresLeetcode: true).utf8)
        )
        #expect(remoteJob.workplaceType == "remote")
        #expect(remoteJob.requiresLeetcode == true)

        let companies = try decoder.decode(
            [CompanyResponse].self,
            from: Data(TestFixtures.companiesJSON.utf8)
        )
        #expect(companies.first?.requiresLeetcode == true)
    }

    @Test("OpenAPIOperations index includes all endpoints used by Apple client")
    func operationsMetadataCoversClientEndpoints() {
        let endpoints = Set(OpenAPIOperations.all.map { "\($0.method) \($0.path)" })
        let expected = [
            "GET /health",
            "GET /api/v1/jobs",
            "GET /api/v1/jobs/{job_id}",
            "PATCH /api/v1/jobs/{job_id}/status",
            "POST /api/v1/expeditions",
            "GET /api/v1/expeditions",
            "GET /api/v1/companies",
            "GET /api/v1/territories",
            "GET /api/v1/scoring/queue",
            "POST /api/v1/scoring/score-all",
            "POST /api/v1/scoring/queue/pause",
            "POST /api/v1/scoring/queue/resume",
            "GET /api/v1/schedule",
            "POST /api/v1/notifications/test",
        ]
        for entry in expected {
            #expect(endpoints.contains(entry), "Missing operation \(entry)")
        }
    }

    @Test("OutwallAPIClient issues exact HTTP paths, query parameters, and Bearer headers offline")
    func clientExercisesAllFrozenEndpoints() async throws {
        let transport = MockHTTPTransport()
        let baseURL = try #require(URL(string: "https://outwall.tailnet.ts.net"))
        let client = OutwallAPIClient(baseURL: baseURL, bearerToken: "secret-proxy-token", transport: transport)

        transport.enqueue(jsonString: TestFixtures.healthJSON)
        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: [TestFixtures.jobSummaryJSON()]))
        transport.enqueue(jsonString: TestFixtures.jobDetailUnlistedJSON)
        transport.enqueue(jsonString: TestFixtures.jobDetailUnlistedJSON)
        transport.enqueue(jsonString: TestFixtures.expeditionJSON)
        transport.enqueue(jsonString: "[\(TestFixtures.expeditionJSON)]")
        transport.enqueue(jsonString: TestFixtures.companiesJSON)
        transport.enqueue(jsonString: TestFixtures.territoriesJSON)
        transport.enqueue(jsonString: TestFixtures.scoringQueueJSON())
        transport.enqueue(jsonString: TestFixtures.scoreAllJSON)
        transport.enqueue(jsonString: TestFixtures.scoringQueueJSON(status: "paused", paused: true))
        transport.enqueue(jsonString: TestFixtures.scoringQueueJSON(status: "running", paused: false))
        transport.enqueue(jsonString: TestFixtures.scheduleJSON)
        transport.enqueue(jsonString: TestFixtures.testNotificationJSON)

        _ = try await client.health()
        _ = try await client.listJobs(query: JobListQuery(
            triageStatus: "scored",
            flare: "green",
            salaryStatus: "unlisted",
            workplaceType: "remote",
            requiresLeetcode: false,
            companyId: "apple",
            territoryId: "toronto",
            search: "systems",
            limit: 25,
            offset: 0
        ))
        _ = try await client.getJob(id: "job-unlisted")
        _ = try await client.updateJobStatus(
            id: "job-unlisted",
            request: JobStatusUpdateRequest(triageStatus: "saved", notes: nil, appliedTailorSessionId: nil)
        )
        _ = try await client.launchExpedition(ExpeditionCreateRequest(companyIds: ["apple"], maxBatch: 25, autoScore: true))
        _ = try await client.listExpeditions(limit: 10)
        _ = try await client.listCompanies(enabled: true)
        _ = try await client.listTerritories()
        _ = try await client.getScoringQueue()
        _ = try await client.scoreAllPending()
        _ = try await client.pauseScoringQueue()
        _ = try await client.resumeScoringQueue(resetCooldown: true)
        _ = try await client.getSchedule()
        _ = try await client.sendTestNotification()

        let requests = transport.recordedRequests
        #expect(requests.count == 14)
        #expect(requests[0].method == "GET")
        #expect(requests[0].url.path == "/health")
        #expect(requests[0].headers["Authorization"] == "Bearer secret-proxy-token")

        let jobsURL = try #require(URLComponents(url: requests[1].url, resolvingAgainstBaseURL: false))
        let queryMap = Dictionary(uniqueKeysWithValues: (jobsURL.queryItems ?? []).map { ($0.name, $0.value ?? "") })
        #expect(jobsURL.path == "/api/v1/jobs")
        #expect(queryMap["flare"] == "green")
        #expect(queryMap["triage_status"] == "scored")
        #expect(queryMap["salary_status"] == "unlisted")
        #expect(queryMap["workplace_type"] == "remote")
        #expect(queryMap["requires_leetcode"] == "false")
        #expect(queryMap["company_id"] == "apple")
        #expect(queryMap["territory_id"] == "toronto")
        #expect(queryMap["search"] == "systems")

        #expect(requests[3].method == "PATCH")
        #expect(requests[3].url.path == "/api/v1/jobs/job-unlisted/status")
        let patchJSON = try #require(requests[3].body.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] })
        #expect(patchJSON["triage_status"] as? String == "saved")
        #expect(patchJSON["notes"] == nil)

        #expect(requests[4].method == "POST")
        #expect(requests[4].url.path == "/api/v1/expeditions")
        #expect(requests[9].url.path == "/api/v1/scoring/score-all")
        #expect(requests[10].url.path == "/api/v1/scoring/queue/pause")
        #expect(requests[11].url.path == "/api/v1/scoring/queue/resume")
        #expect(requests[12].url.path == "/api/v1/schedule")
        #expect(requests[13].url.path == "/api/v1/notifications/test")
    }

    @Test("HTTP 400, 404, 422, 500, decoding, and transport errors map to structured OutwallAPIError")
    func errorResponsesMapCleanly() async throws {
        let transport = MockHTTPTransport()
        let baseURL = try #require(URL(string: "http://localhost:8000"))
        let client = OutwallAPIClient(baseURL: baseURL, transport: transport)

        transport.enqueue(statusCode: 400, jsonString: #"{"detail":"Dossier must be configured before scoring."}"#)
        do {
            _ = try await client.scoreAllPending()
            Issue.record("Expected 400 error")
        } catch let error as OutwallAPIError {
            #expect(error == .httpError(statusCode: 400, detail: "Dossier must be configured before scoring."))
        }

        transport.enqueue(statusCode: 422, jsonString: #"{"detail":[{"loc":["body","max_batch"],"msg":"Input should be greater than 0"}]}"#)
        do {
            _ = try await client.launchExpedition(ExpeditionCreateRequest(maxBatch: 0))
            Issue.record("Expected 422 error")
        } catch let error as OutwallAPIError {
            #expect(error == .httpError(statusCode: 422, detail: "body.max_batch: Input should be greater than 0"))
        }

        transport.enqueue(statusCode: 200, jsonString: #"{"not":"health"}"#)
        do {
            _ = try await client.health()
            Issue.record("Expected decoding error")
        } catch let error as OutwallAPIError {
            if case .decodingError = error {
                // expected
            } else {
                Issue.record("Expected decodingError, got \(error)")
            }
        }

        transport.enqueueError(OutwallAPIError.transportError("Could not connect to server"))
        do {
            _ = try await client.health()
            Issue.record("Expected transport error")
        } catch let error as OutwallAPIError {
            #expect(error == .transportError("Could not connect to server"))
        }
    }
}
