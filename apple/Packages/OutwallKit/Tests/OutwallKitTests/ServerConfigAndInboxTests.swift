import Foundation
import OutwallAPI
import OutwallCore
import Testing

@Suite("Server Configuration, Inbox, Salary, and Expedition Tests")
struct ServerConfigAndInboxTests {
    @Test("Validates localhost, Tailscale MagicDNS/CGNAT, and HTTPS VPS URLs with cleartext warnings")
    @MainActor
    func serverURLValidationAndKeychainIsolation() async throws {
        let kv = InMemoryKeyValueStore()
        let secrets = InMemorySecretStore()
        let store = ServerConfigurationStore(keyValueStore: kv, secretStore: secrets)

        #expect(store.applyServerURL("http://localhost:8000/") == true)
        #expect(store.serverURL.absoluteString == "http://localhost:8000")
        #expect(store.cleartextWarning == nil)

        #expect(store.applyServerURL("http://100.64.10.12:8000/") == true)
        #expect(store.serverURL.absoluteString == "http://100.64.10.12:8000")
        #expect(store.cleartextWarning == nil)

        #expect(store.applyServerURL("https://outwall.tailnet.ts.net/") == true)
        #expect(store.serverURL.absoluteString == "https://outwall.tailnet.ts.net")
        #expect(store.cleartextWarning == nil)

        #expect(store.applyServerURL("http://jobs.example.com/") == true)
        #expect(store.cleartextWarning != nil)

        #expect(store.applyServerURL("ftp://jobs.example.com") == false)
        #expect(store.validationError != nil)
        #expect(store.applyServerURL("") == false)

        // Bearer tokens go strictly to SecretStore, never KeyValueStore.
        store.bearerTokenInput = "proxy-secret-abc"
        try store.saveBearerToken()
        #expect(store.hasStoredBearerToken == true)
        #expect(store.currentBearerToken == "proxy-secret-abc")
        #expect(kv.string(forKey: "server-token:http://jobs.example.com") == nil)

        // Connection test hits /health and records defaultUserId.
        let transport = MockHTTPTransport()
        transport.enqueue(jsonString: TestFixtures.healthJSON)
        store.urlInput = "https://outwall.tailnet.ts.net"
        let healthResult = await store.testConnection(transport: transport)
        #expect(healthResult?.health.defaultUserId == "local-default")
        #expect(transport.recordedRequests.first?.url.path == "/health")
    }

    @Test("SalaryFormatter explicitly preserves unlisted salaries alongside floor context")
    func salaryFormatterPreservesUnlisted() throws {
        let decoder = OutwallJSONCoding.makeDecoder()
        let unlistedDetail = try decoder.decode(
            JobDetailResponse.self,
            from: Data(TestFixtures.jobDetailUnlistedJSON.utf8)
        )
        let unlistedText = SalaryFormatter.summary(for: unlistedDetail)
        #expect(unlistedText == "Salary unlisted · Floor CAD 190,000")

        let meetsSummary = try decoder.decode(
            JobSummaryResponse.self,
            from: Data(TestFixtures.jobSummaryJSON().utf8)
        )
        let meetsText = SalaryFormatter.summary(for: meetsSummary, floorAmount: 190000, floorCurrency: "CAD")
        #expect(meetsText == "CAD 220,000 - 250,000 · Floor CAD 190,000")
    }

    @Test("FlareInboxViewModel maps buckets, resets filter offset, and rolls back failed swipe triage")
    @MainActor
    func inboxBucketsFiltersAndOptimisticRollback() async throws {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = FlareInboxViewModel(client: client)

        let greenJob = TestFixtures.jobSummaryJSON(id: "job-1", flare: "green", triageStatus: "scored")
        let amberJob = TestFixtures.jobSummaryJSON(id: "job-2", flare: "amber", triageStatus: "scored")

        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: [greenJob]))
        await vm.selectBucket(.green)
        #expect(vm.jobs.map(\.id) == ["job-1"])
        #expect(transport.recordedRequests.last?.url.query?.contains("flare=green") == true)
        #expect(transport.recordedRequests.last?.url.query?.contains("triage_status=scored") == true)

        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: [amberJob]))
        await vm.selectBucket(.amber)
        #expect(transport.recordedRequests.last?.url.query?.contains("flare=amber") == true)

        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: []))
        await vm.selectBucket(.saved)
        #expect(transport.recordedRequests.last?.url.query?.contains("triage_status=saved") == true)

        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: []))
        await vm.selectBucket(.applied)
        #expect(transport.recordedRequests.last?.url.query?.contains("triage_status=applied") == true)

        // Apply filters back on Green Flares bucket.
        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: [greenJob]))
        await vm.selectBucket(.green)
        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: [greenJob]))
        await vm.applyFilters(
            territoryId: .some("toronto"),
            companyId: .some("apple"),
            salaryStatus: .some(.unlisted),
            hideLeetcode: true
        )
        let filterQuery = try #require(transport.recordedRequests.last?.url.query)
        #expect(filterQuery.contains("territory_id=toronto"))
        #expect(filterQuery.contains("company_id=apple"))
        #expect(filterQuery.contains("salary_status=unlisted"))
        #expect(filterQuery.contains("requires_leetcode=false"))
        #expect(filterQuery.contains("offset=0"))
        #expect(vm.hideLeetcode == true)
        #expect(vm.hasActiveFilters == true)

        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: [greenJob]))
        await vm.clearFilters()
        #expect(vm.hideLeetcode == false)
        #expect(vm.hasActiveFilters == false)
        let clearedQuery = try #require(transport.recordedRequests.last?.url.query)
        #expect(!clearedQuery.contains("requires_leetcode="))

        // Failed triage rolls back optimistic removal.
        transport.enqueue(statusCode: 500, jsonString: #"{"detail":"Database unavailable"}"#)
        let succeeded = await vm.applyTriage(jobId: "job-1", status: "saved")
        #expect(succeeded == false)
        #expect(vm.jobs.map(\.id) == ["job-1"])
        #expect(vm.selectedJobId == "job-1")
        #expect(vm.errorMessage?.contains("500") == true)

        // Successful triage removes from scored Green bucket.
        transport.enqueue(jsonString: TestFixtures.jobDetailUnlistedJSON)
        let savedOK = await vm.applyTriage(jobId: "job-1", status: "saved")
        #expect(savedOK == true)
        #expect(vm.jobs.isEmpty)
    }

    @Test("JobDetailViewModel saves notes without overwriting triage_status")
    @MainActor
    func jobDetailNotesPreservesTriageStatus() async throws {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let detailVM = JobDetailViewModel(client: client)

        transport.enqueue(jsonString: TestFixtures.jobDetailUnlistedJSON)
        await detailVM.loadJob(id: "job-unlisted")
        #expect(detailVM.detail?.whyFit != nil)
        #expect(detailVM.notesDraft == "Follow up with hiring manager.")

        detailVM.notesDraft = "Updated note after referral chat."
        transport.enqueue(jsonString: TestFixtures.jobDetailUnlistedJSON)
        let ok = await detailVM.saveNotes()
        #expect(ok == true)

        let req = try #require(transport.recordedRequests.last)
        let body = try #require(req.body.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] })
        #expect(body["notes"] as? String == "Updated note after referral chat.")
        #expect(body["triage_status"] == nil)
    }

    @Test("macOS KeyboardShortcutRouter suppresses single-key triage while text input has focus")
    func keyboardShortcutSuppression() {
        #expect(KeyboardShortcutRouter.resolve(key: "j", isTextInputFocused: true) == nil)
        #expect(KeyboardShortcutRouter.resolve(key: "s", isTextInputFocused: true) == nil)
        #expect(KeyboardShortcutRouter.resolve(key: "g", isTextInputFocused: true) == nil)
        #expect(KeyboardShortcutRouter.resolve(key: "r", modifiers: [.command], isTextInputFocused: true) == .refreshInbox)

        #expect(KeyboardShortcutRouter.resolve(key: "j", isTextInputFocused: false) == .nextJob)
        #expect(KeyboardShortcutRouter.resolve(key: "k", isTextInputFocused: false) == .previousJob)
        #expect(KeyboardShortcutRouter.resolve(key: "s", isTextInputFocused: false) == .saveJob)
        #expect(KeyboardShortcutRouter.resolve(key: "a", isTextInputFocused: false) == .markApplied)
        #expect(KeyboardShortcutRouter.resolve(key: "x", isTextInputFocused: false) == .dismissJob)
        #expect(KeyboardShortcutRouter.resolve(key: "o", isTextInputFocused: false) == .openPosting)
        #expect(KeyboardShortcutRouter.resolve(key: "g", isTextInputFocused: false) == .openGapSheet)
        #expect(KeyboardShortcutRouter.resolve(key: "e", modifiers: [.command, .shift], isTextInputFocused: false) == .launchExpedition)
        #expect(KeyboardShortcutRouter.resolve(key: "2", modifiers: [.command], isTextInputFocused: false) == .selectBucket(.amber))
    }

    @Test("ExpeditionViewModel records funnel telemetry and controls scoring queue")
    @MainActor
    func expeditionLaunchAndQueueControls() async {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = ExpeditionViewModel(client: client)

        vm.targetAllEnabledCompanies = false
        vm.selectedCompanyIds = ["nvidia", "apple"]
        vm.maxBatch = 25

        transport.enqueue(jsonString: TestFixtures.expeditionJSON)
        transport.enqueue(jsonString: TestFixtures.scoringQueueJSON())
        let launched = await vm.launchExpedition()
        #expect(launched?.rawFetched == 120)
        #expect(launched?.queuedForScoring == 8)
        #expect(vm.queueStatus?.pendingFlareBacklog == 5)

        transport.enqueue(jsonString: TestFixtures.scoreAllJSON)
        await vm.scoreAllPending()
        #expect(transport.recordedRequests.last?.url.path == "/api/v1/scoring/score-all")

        transport.enqueue(jsonString: TestFixtures.scoringQueueJSON(status: "paused", paused: true))
        await vm.pauseQueue()
        #expect(vm.queueStatus?.paused == true)

        transport.enqueue(jsonString: TestFixtures.scoringQueueJSON(status: "running", paused: false))
        await vm.resumeQueue(resetCooldown: true)
        #expect(vm.queueStatus?.paused == false)
    }
}
