import Foundation
import OutwallAPI
import OutwallCore
import Testing

@Suite("Scout HQ Full Parity API and ViewModel Tests")
struct ScoutHQParityTests {
    private static let dossierJSON = """
    {
      "id": "dos-1",
      "user_id": "local-default",
      "headline": "Staff Systems Engineer",
      "summary": "Distributed infrastructure and Apple/Linux systems.",
      "work_authorization": {
        "us_citizen": false,
        "canadian_citizen": true,
        "us_work_authorized": false,
        "canada_work_authorized": true,
        "requires_sponsorship": false,
        "has_security_clearance": false,
        "security_clearances": [],
        "itar_eligible": false
      },
      "role_archetypes": [
        {
          "name": "Distributed Systems Lead",
          "description": "Control planes and telemetry",
          "target_titles": ["Staff Systems Engineer"],
          "key_strengths": ["Swift", "Python"],
          "priority": 10
        }
      ],
      "skills": [
        {
          "category": "Languages",
          "items": ["Swift", "Python"]
        }
      ],
      "verified_skills": ["Swift", "Python", "Kubernetes"],
      "experience_highlights": [
        {
          "organization": "Acme Cloud",
          "role": "Senior Engineer",
          "location": "Toronto, ON",
          "period": "2022 - Present",
          "title_variants": {},
          "highlights": ["Cut p99 latency by 35%"],
          "technologies": ["Python", "Kubernetes"]
        }
      ],
      "verified_facts": [
        {
          "id": "fact-1",
          "category": "general",
          "statement": "Led 6-person infrastructure team.",
          "tags": ["leadership"],
          "source": "manual",
          "created_at": "2026-12-17T10:00:00Z"
        }
      ],
      "education": [],
      "publications": [],
      "publication_records": [
        {
          "citation": "Rivera, A. Zero-Copy Scheduling. NetSys, 2019.",
          "authors": "Alex Rivera, Jordan Lee"
        }
      ],
      "optional_academic_experience": {
        "include_by_default": false,
        "roles": [
          {
            "id": "pacific_ra",
            "title": "Research Assistant",
            "company": "Pacific Institute of Technology",
            "location": "Vancouver, BC",
            "dates": "2017 - 2019",
            "bullets": ["Modeled packet scheduling algorithms."]
          }
        ]
      },
      "non_experience_guardrails": [
        {
          "skill": "CUDA",
          "keywords": ["cuda"],
          "reason": "No production CUDA kernel experience.",
          "require_mandatory_context": true,
          "do_not_claim": true,
          "do_not_ask_again": true,
          "added_at": "2026-12-17T10:00:00Z"
        }
      ],
      "years_of_experience": null,
      "yoe_green_max_overage": 2,
      "yoe_amber_max_overage": 4,
      "effective_years_of_experience": 6,
      "source_format": "yaml",
      "created_at": "2026-12-17T10:00:00Z",
      "updated_at": "2026-12-17T10:00:00Z"
    }
    """

    private static let dossierYAMLExportJSON = #"""
    {
      "filename": "master_experience.yaml",
      "yaml_content": "headline: Staff Systems Engineer\nskills:\n  - category: Systems\n    items:\n      - Linux\n"
    }
    """#

    private static let awaitingTailorSessionJSON = """
    {
      "id": "ts-1",
      "user_id": "local-default",
      "job_id": "job-unlisted",
      "status": "awaiting_gap_answers",
      "provider": "gemini",
      "model": "gemini-2.5-flash",
      "gap_questions": [
        {
          "id": "q-1",
          "skill": "Kubernetes Operators",
          "importance": "high",
          "jd_context": "Custom Kubernetes operator lifecycle management",
          "question": "Have you authored production Kubernetes operators?"
        },
        {
          "id": "q-2",
          "skill": "eBPF",
          "importance": "medium",
          "jd_context": "Kernel telemetry tracing",
          "question": "Have you authored production eBPF programs?"
        },
        {
          "id": "q-3",
          "skill": "Rust",
          "importance": "low",
          "jd_context": "Systems tooling",
          "question": "Have you shipped Rust services?"
        }
      ],
      "gap_answers": [],
      "tailored_content": null,
      "interview_prep": null,
      "pdf_filename": null,
      "pdf_ready": false,
      "page_count": null,
      "compile_attempts": 0,
      "error_message": null,
      "created_at": "2026-12-17T11:00:00Z",
      "updated_at": "2026-12-17T11:00:00Z"
    }
    """

    private static let completedTailorSessionJSON = """
    {
      "id": "ts-1",
      "user_id": "local-default",
      "job_id": "job-unlisted",
      "status": "completed",
      "provider": "gemini",
      "model": "gemini-2.5-flash",
      "gap_questions": [
        {
          "id": "q-1",
          "skill": "Kubernetes Operators",
          "importance": "high",
          "jd_context": "Custom Kubernetes operator lifecycle management",
          "question": "Have you authored production Kubernetes operators?"
        }
      ],
      "gap_answers": [
        {
          "question_id": "q-1",
          "status": "adjacent",
          "skill": "Kubernetes Operators",
          "user_context": "Built controller loops with Helm and Go",
          "save_to_dossier": true,
          "remember_non_experience": false
        }
      ],
      "tailored_content": {
        "headline": "Staff Distributed Systems Engineer",
        "summary": "Systems engineer focused on Kubernetes control planes and telemetry.",
        "skill_groups": [
          {"category": "Infrastructure", "items": ["Kubernetes", "Go", "Python"]}
        ],
        "experience_sections": [
          {
            "organization": "Acme Cloud",
            "role": "Senior Engineer",
            "location": "Toronto, ON",
            "period": "2022 - Present",
            "bullets": ["Built multi-region Kubernetes controllers reducing p99 latency 35%."]
          }
        ],
        "education": [],
        "publications": [],
        "education_lines": []
      },
      "interview_prep": {
        "matched_keywords": ["kubernetes", "go"],
        "gap_talking_points": [
          {
            "skill": "Kubernetes Operators",
            "disposition": "adjacent",
            "talking_point": "Frame Helm/Go reconciliation loops as operator-equivalent experience."
          }
        ]
      },
      "pdf_filename": "resume-ts-1.pdf",
      "pdf_ready": true,
      "page_count": 1,
      "compile_attempts": 1,
      "error_message": null,
      "created_at": "2026-12-17T11:00:00Z",
      "updated_at": "2026-12-17T11:01:00Z"
    }
    """

    @Test("ExpeditionViewModel handles company checks, toggles, add/delete, expedition score, and queue retry")
    @MainActor
    func expeditionSourcesAndQueueRetry() async {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = ExpeditionViewModel(client: client)

        transport.enqueue(jsonString: "[\(TestFixtures.expeditionJSON)]")
        transport.enqueue(jsonString: TestFixtures.scoringQueueJSON())
        transport.enqueue(jsonString: TestFixtures.companiesJSON)
        await vm.refreshOverview()
        #expect(vm.companies.count == 2)

        transport.enqueue(jsonString: #"{"results":[{"company_id":"apple","ok":true,"sample_count":25,"note":"healthy","error":null}]}"#)
        await vm.checkSources(companyIds: ["apple"])
        #expect(vm.companyChecks["apple"]?.ok == true)
        #expect(vm.companyChecks["apple"]?.sampleCount == 25)

        let toggledAppleJSON = #"{"id":"apple","name":"Apple","connector_type":"apple","connector_config_json":{},"broad_portal":true,"requires_leetcode":true,"enabled":false,"last_checked_at":null,"last_error":null}"#
        transport.enqueue(jsonString: toggledAppleJSON)
        await vm.toggleCompanyEnabled(vm.companies[0])
        #expect(vm.companies.first(where: { $0.id == "apple" })?.enabled == false)

        // Toggle requires_leetcode succeeds and notifies onCompaniesChanged.
        var companiesChangedCount = 0
        vm.onCompaniesChanged = { companiesChangedCount += 1 }
        let untaggedAppleJSON = #"{"id":"apple","name":"Apple","connector_type":"apple","connector_config_json":{},"broad_portal":true,"requires_leetcode":false,"enabled":false,"last_checked_at":null,"last_error":null}"#
        transport.enqueue(jsonString: untaggedAppleJSON)
        let appleBefore = try! #require(vm.companies.first(where: { $0.id == "apple" }))
        await vm.toggleCompanyRequiresLeetcode(appleBefore)
        #expect(vm.companies.first(where: { $0.id == "apple" })?.requiresLeetcode == false)
        #expect(companiesChangedCount == 1)

        // Failed toggle keeps row state unchanged and surfaces errorMessage.
        transport.enqueue(statusCode: 500, jsonString: #"{"detail":"Write failed"}"#)
        let appleAfter = try! #require(vm.companies.first(where: { $0.id == "apple" }))
        await vm.toggleCompanyRequiresLeetcode(appleAfter)
        #expect(vm.companies.first(where: { $0.id == "apple" })?.requiresLeetcode == false)
        #expect(vm.errorMessage?.contains("Write failed") == true)

        let createdStripeJSON = #"{"id":"stripe","name":"Stripe","connector_type":"greenhouse","connector_config_json":{"board_token":"stripe"},"broad_portal":false,"requires_leetcode":true,"enabled":true,"last_checked_at":null,"last_error":null}"#
        transport.enqueue(jsonString: createdStripeJSON)
        let added = await vm.addCompany(CompanyCreate(id: "stripe", name: "Stripe", connectorType: "greenhouse", requiresLeetcode: true))
        #expect(added == true)
        #expect(vm.companies.first(where: { $0.id == "stripe" })?.requiresLeetcode == true)
        if let createBody = transport.recordedRequests.last?.body,
           let createObj = try? JSONSerialization.jsonObject(with: createBody) as? [String: Any] {
            #expect(createObj["requires_leetcode"] as? Bool == true)
        } else {
            Issue.record("Expected JSON body for createCompany")
        }

        transport.enqueue(statusCode: 204, jsonString: "")
        await vm.deleteCompany(id: "stripe")
        #expect(!vm.companies.contains(where: { $0.id == "stripe" }))

        transport.enqueue(jsonString: #"{"expedition_id":"exp-1","provider":"gemini","model":"gemini-2.5-flash","status":"completed","attempted":2,"scored":2,"failed":0,"green":1,"amber":1,"red":0,"hard_rule_overrides":0,"chunks_processed":1,"pending_job_ids":[],"errors":{},"results":[]}"#)
        transport.enqueue(jsonString: TestFixtures.scoringQueueJSON())
        await vm.scoreExpedition(id: "exp-1")
        #expect(vm.lastScoreResponse?.green == 1)

        transport.enqueue(jsonString: #"{"retried_count":2,"queue":\#(TestFixtures.scoringQueueJSON())}"#)
        await vm.retryFailedQueue()
        #expect(transport.recordedRequests.last?.url.path == "/api/v1/scoring/queue/retry-failed")
    }

    @Test("TerritoriesViewModel validates salary floors inline and saves via PUT /api/v1/territories")
    @MainActor
    func territoriesValidationAndSave() async throws {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = TerritoriesViewModel(client: client)

        transport.enqueue(jsonString: TestFixtures.territoriesJSON)
        await vm.loadTerritories()
        #expect(vm.drafts.count == 1)
        #expect(vm.drafts[0].slug == "toronto")

        // Invalid salary <= 0 fails inline without sending PUT.
        var bad = vm.drafts[0]
        bad.minBaseSalaryText = "0"
        vm.updateDraft(bad)
        let invalidSave = await vm.saveTerritories()
        #expect(invalidSave == false)
        #expect(vm.errorMessage != nil)
        #expect(transport.recordedRequests.count == 1)

        // Valid update sends PUT /api/v1/territories.
        var valid = vm.drafts[0]
        valid.minBaseSalaryText = "205000"
        vm.updateDraft(valid)
        transport.enqueue(jsonString: TestFixtures.territoriesJSON)
        let validSave = await vm.saveTerritories()
        #expect(validSave == true)
        #expect(transport.recordedRequests.last?.method == "PUT")
        #expect(transport.recordedRequests.last?.url.path == "/api/v1/territories")
    }

    @Test("DossierViewModel handles 404 onboarding, 422 YAML draft preservation, PATCH quick-add, and PUT save")
    @MainActor
    func dossierLifecycleAndGuardrails() async {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = DossierViewModel(client: client)

        transport.enqueue(statusCode: 404, jsonString: #"{"detail":"Dossier not found."}"#)
        await vm.loadDossier()
        #expect(vm.needsOnboarding == true)

        vm.yamlDraft = "invalid: [yaml"
        transport.enqueue(statusCode: 422, jsonString: #"{"detail":"Invalid YAML syntax"}"#)
        let badImport = await vm.importYAML()
        #expect(badImport == false)
        #expect(vm.yamlDraft == "invalid: [yaml")

        transport.enqueue(jsonString: Self.dossierJSON)
        let okImport = await vm.importYAML()
        #expect(okImport == true)
        #expect(vm.needsOnboarding == false)
        #expect(vm.nonExperienceGuardrails.first?.skill == "CUDA")

        transport.enqueue(jsonString: Self.dossierJSON)
        let patched = await vm.quickAppend(skill: "Rust", factStatement: "Shipped async runtime.", guardrailSkill: "FPGA")
        #expect(patched == true)
        #expect(transport.recordedRequests.last?.method == "PATCH")

        transport.enqueue(jsonString: Self.dossierJSON)
        let saved = await vm.saveDossier()
        #expect(saved == true)
        #expect(transport.recordedRequests.last?.method == "PUT")
    }

    @Test("DossierViewModel previews YoE bands, blocks invalid overages, and persists YoE fields on PUT")
    @MainActor
    func dossierExperienceGuardrailsValidationAndSave() async throws {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = DossierViewModel(client: client)

        transport.enqueue(jsonString: Self.dossierJSON)
        await vm.loadDossier()
        #expect(vm.effectiveYearsOfExperience == 6)
        #expect(vm.publicationRecords.first?.authors == "Alex Rivera, Jordan Lee")
        #expect(vm.optionalAcademicExperience.roles.first?.id == "pacific_ra")
        #expect(vm.experienceBandSummary?.green == "0–8 yrs")
        #expect(vm.experienceBandSummary?.amber == "9–10 yrs")
        #expect(vm.experienceBandSummary?.red == "11+ yrs")

        // Half-up rounding preview for decimal override 5.75 -> 6
        vm.yearsOfExperienceText = "5.75"
        #expect(vm.previewEffectiveYearsOfExperience == 6)

        // Invalid overage (amber < green) fails inline without sending PUT
        vm.yoeGreenMaxOverageText = "2"
        vm.yoeAmberMaxOverageText = "1"
        #expect(vm.experienceGuardrailValidationError != nil)
        let badSave = await vm.saveDossier()
        #expect(badSave == false)
        #expect(vm.errorMessage?.contains("Max Amber stretch") == true)
        #expect(transport.recordedRequests.count == 1)

        // Valid save sends PUT with YoE override and overage fields
        vm.yoeAmberMaxOverageText = "4"
        #expect(vm.experienceGuardrailValidationError == nil)
        transport.enqueue(jsonString: Self.dossierJSON)
        let okSave = await vm.saveDossier()
        #expect(okSave == true)
        let putReq = try #require(transport.recordedRequests.last)
        #expect(putReq.method == "PUT")
        #expect(putReq.url.path == "/api/v1/dossier")
        let bodyData = try #require(putReq.body)
        let bodyObj = try #require(JSONSerialization.jsonObject(with: bodyData) as? [String: Any])
        #expect(bodyObj["years_of_experience"] as? Double == 5.75)
        #expect(bodyObj["yoe_green_max_overage"] as? Int == 2)
        #expect(bodyObj["yoe_amber_max_overage"] as? Int == 4)
        let records = bodyObj["publication_records"] as? [[String: Any]]
        #expect(records?.first?["authors"] as? String == "Alex Rivera, Jordan Lee")
        let academic = bodyObj["optional_academic_experience"] as? [String: Any]
        let roles = academic?["roles"] as? [[String: Any]]
        #expect(academic?["include_by_default"] as? Bool == false)
        #expect(roles?.first?["id"] as? String == "pacific_ra")
    }

    @Test("DossierViewModel exports YAML via GET /api/v1/dossier/export-yaml and writes a shareable file")
    @MainActor
    func dossierYAMLExportSuccess() async throws {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = DossierViewModel(client: client)

        transport.enqueue(jsonString: Self.dossierJSON)
        await vm.loadDossier()
        #expect(vm.dossier?.headline == "Staff Systems Engineer")

        transport.enqueue(jsonString: Self.dossierYAMLExportJSON)
        let exported = await vm.exportYAML()
        #expect(exported == true)
        let request = try #require(transport.recordedRequests.last)
        #expect(request.method == "GET")
        #expect(request.url.path == "/api/v1/dossier/export-yaml")
        #expect(vm.isExporting == false)
        #expect(vm.exportedFilename == "master_experience.yaml")
        #expect(vm.exportedYAML == "headline: Staff Systems Engineer\nskills:\n  - category: Systems\n    items:\n      - Linux\n")
        let fileURL = try #require(vm.exportedFileURL)
        #expect(fileURL.lastPathComponent == "master_experience.yaml")
        #expect(try String(contentsOf: fileURL, encoding: .utf8) == vm.exportedYAML)
        #expect(vm.dossier?.headline == "Staff Systems Engineer")
        #expect(vm.errorMessage == nil)
    }

    @Test("DossierViewModel surfaces YAML export errors and clears loading state")
    @MainActor
    func dossierYAMLExportFailure() async {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = DossierViewModel(client: client)

        transport.enqueue(jsonString: Self.dossierJSON)
        await vm.loadDossier()
        #expect(vm.dossier?.headline == "Staff Systems Engineer")

        transport.enqueue(
            statusCode: 404,
            jsonString: #"{"detail":"Dossier not configured for current user."}"#
        )
        let exported = await vm.exportYAML()
        #expect(exported == false)
        #expect(vm.isExporting == false)
        #expect(vm.errorMessage?.contains("Dossier not configured for current user.") == true)
        #expect(vm.exportedYAML == nil)
        #expect(vm.exportedFilename == nil)
        #expect(vm.exportedFileURL == nil)
        #expect(vm.dossier?.headline == "Staff Systems Engineer")
        let request = transport.recordedRequests.last
        #expect(request?.method == "GET")
        #expect(request?.url.path == "/api/v1/dossier/export-yaml")
    }

    @Test("ScheduleViewModel loads, saves PUT /api/v1/schedule, and triggers test notifications")
    @MainActor
    func scheduleSaveAndValidation() async {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = ScheduleViewModel(client: client)

        transport.enqueue(jsonString: TestFixtures.scheduleJSON)
        await vm.loadSchedule()
        #expect(vm.enabled == true)
        #expect(vm.cronExpression == "0 8 * * *")

        vm.cronExpression = "invalid-cron"
        transport.enqueue(statusCode: 422, jsonString: #"{"detail":"Invalid 5-field cron expression"}"#)
        let badSave = await vm.saveSchedule()
        #expect(badSave == false)
        #expect(vm.errorMessage?.contains("422") == true)

        vm.cronExpression = CronPreset.twiceDaily.rawValue
        transport.enqueue(jsonString: TestFixtures.scheduleJSON)
        let okSave = await vm.saveSchedule()
        #expect(okSave == true)
        #expect(transport.recordedRequests.last?.method == "PUT")

        transport.enqueue(jsonString: TestFixtures.testNotificationJSON)
        await vm.sendTestNotification()
        #expect(vm.testNotificationResponse?.sentCount == 2)
    }

    @Test("TailorResumeViewModel runs 3-step Skill Check -> Generating -> PDF preview & Mark Applied")
    @MainActor
    func tailorResumeThreeStepFlow() async throws {
        let kv = InMemoryKeyValueStore()
        let configStore = ServerConfigurationStore(keyValueStore: kv, secretStore: InMemorySecretStore())
        configStore.saveResumeHeader(CandidateHeaderInput(
            fullName: "Ada Lovelace",
            email: "ada@example.com",
            phone: "+1-555-0100",
            location: "Toronto, ON"
        ))

        let reloadedStore = ServerConfigurationStore(keyValueStore: kv, secretStore: InMemorySecretStore())
        #expect(reloadedStore.hasResumeHeader == true)
        #expect(reloadedStore.resumeHeader.fullName == "Ada Lovelace")

        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = TailorResumeViewModel(
            jobId: "job-unlisted",
            jobTitle: "Staff Architect",
            client: client,
            initialHeader: reloadedStore.resumeHeader,
            onHeaderChanged: { updated in
                reloadedStore.saveResumeHeader(updated)
            }
        )
        #expect(vm.headerFullName == "Ada Lovelace")
        #expect(vm.headerEmail == "ada@example.com")

        transport.enqueue(jsonString: "[]")
        await vm.loadSessions()
        #expect(vm.activeSession == nil)

        transport.enqueue(statusCode: 201, jsonString: Self.awaitingTailorSessionJSON)
        await vm.startNewSession()
        #expect(vm.activeSession?.status == "awaiting_gap_answers")
        #expect(vm.activeSession?.gapQuestions.count == 3)

        var d1 = vm.answerBinding(for: "q-1")
        d1.status = "adjacent"
        d1.userContext = "Built controller loops with Helm and Go"
        d1.saveToDossier = true // Should be sanitized to false on adjacent.
        vm.updateAnswer(d1)

        var d2 = vm.answerBinding(for: "q-2")
        d2.status = "none"
        d2.userContext = "Should be omitted"
        d2.rememberNonExperience = true
        vm.updateAnswer(d2)

        var d3 = vm.answerBinding(for: "q-3")
        d3.status = "confirmed"
        d3.userContext = "Shipped async Rust CLI tools"
        d3.saveToDossier = true
        vm.updateAnswer(d3)

        vm.headerLocation = "Montreal, QC"

        transport.enqueue(jsonString: Self.completedTailorSessionJSON)
        let fakePDF = Data("%PDF-1.4\n%Outwall mock PDF\n".utf8)
        transport.enqueue(statusCode: 200, data: fakePDF)
        let confirmed = await vm.confirmAndGenerate()
        #expect(confirmed == true)
        #expect(vm.activeSession?.status == "completed")
        #expect(vm.pdfData == fakePDF)
        #expect(vm.pdfFileURL != nil)
        #expect(reloadedStore.resumeHeader.location == "Montreal, QC")

        // Verify confirm payload strictly matches OpenAPI enum values and includes candidate_header.
        let confirmReq = try #require(transport.recordedRequests.dropLast(1).last)
        let confirmJSON = try #require(
            confirmReq.body.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        )
        let headerJSON = try #require(confirmJSON["candidate_header"] as? [String: Any])
        #expect(headerJSON["full_name"] as? String == "Ada Lovelace")
        #expect(headerJSON["location"] as? String == "Montreal, QC")
        let sentAnswers = try #require(confirmJSON["answers"] as? [[String: Any]])
        #expect(sentAnswers.count == 3)
        #expect(sentAnswers[0]["status"] as? String == "adjacent")
        #expect(sentAnswers[0]["save_to_dossier"] as? Bool == false)
        #expect(sentAnswers[1]["status"] as? String == "none")
        #expect(sentAnswers[1]["user_context"] == nil)
        #expect(sentAnswers[1]["remember_non_experience"] as? Bool == true)
        #expect(sentAnswers[2]["status"] as? String == "confirmed")
        #expect(sentAnswers[2]["save_to_dossier"] as? Bool == true)

        transport.enqueue(jsonString: TestFixtures.jobDetailUnlistedJSON)
        let applied = await vm.markAppliedWithActiveResume()
        #expect(applied == true)
        let patchBody = try #require(
            transport.recordedRequests.last?.body.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        )
        #expect(patchBody["triage_status"] as? String == "applied")
        #expect(patchBody["applied_tailor_session_id"] as? String == "ts-1")
    }

    @Test("TerritoriesViewModel adds Remote Canada and Remote US presets and persists remote_only via PUT")
    @MainActor
    func territoriesRemotePresetsAndToggle() async throws {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let vm = TerritoriesViewModel(client: client)

        transport.enqueue(jsonString: TestFixtures.territoriesJSON)
        await vm.loadTerritories()
        #expect(vm.drafts.count == 1)
        #expect(vm.hasRemoteCanada == false)
        #expect(vm.drafts[0].remoteOnly == false)

        vm.addRemoteCanadaPreset()
        #expect(vm.hasRemoteCanada == true)
        let preset = try #require(vm.drafts.first(where: { $0.slug == "remote_canada" }))
        #expect(preset.remoteOnly == true)
        #expect(preset.label == "Remote - Canada")
        #expect(preset.country == "CA")
        #expect(preset.currency == "CAD")
        #expect(preset.minBaseSalaryText == "155000")
        #expect(preset.priorityText == "7")
        #expect(preset.stateAbbrev.isEmpty)
        #expect(preset.patternsText.contains("canada"))
        #expect(preset.patternsText.contains("british columbia"))

        // Preset is a no-op when remote_canada already exists.
        vm.addRemoteCanadaPreset()
        #expect(vm.drafts.filter { $0.slug == "remote_canada" }.count == 1)

        // Add the Remote - US preset and verify its defaults.
        #expect(vm.hasRemoteUS == false)
        vm.addRemoteUSPreset()
        #expect(vm.hasRemoteUS == true)
        let usPreset = try #require(vm.drafts.first(where: { $0.slug == "remote_us" }))
        #expect(usPreset.remoteOnly == true)
        #expect(usPreset.label == "Remote - US")
        #expect(usPreset.country == "US")
        #expect(usPreset.currency == "USD")
        #expect(usPreset.minBaseSalaryText == "165000")
        #expect(usPreset.priorityText == "8")
        #expect(usPreset.stateAbbrev.isEmpty)
        #expect(usPreset.patternsText.contains("united states"))
        #expect(usPreset.patternsText.contains("usa"))
        #expect(usPreset.patternsText.contains("us"))

        // US preset is a no-op when remote_us already exists.
        vm.addRemoteUSPreset()
        #expect(vm.drafts.filter { $0.slug == "remote_us" }.count == 1)

        // Toggle Remote Only on an existing territory and verify PUT payload.
        var toronto = vm.drafts[0]
        toronto.remoteOnly = true
        vm.updateDraft(toronto)
        let upsert = try #require(toronto.toUpsert())
        #expect(upsert.remoteOnly == true)

        let savedJSON = """
        [
          {
            "id": "terr-toronto",
            "user_id": "local-default",
            "slug": "toronto",
            "label": "Toronto, ON",
            "country": "CA",
            "currency": "CAD",
            "min_base_salary": 190000,
            "priority": 10,
            "patterns_json": ["toronto", "ontario"],
            "exclude_patterns_json": ["intern"],
            "ambiguous_city_json": {},
            "state_abbrev": "ON",
            "remote_only": true
          },
          {
            "id": "terr-remote",
            "user_id": "local-default",
            "slug": "remote_canada",
            "label": "Remote - Canada",
            "country": "CA",
            "currency": "CAD",
            "min_base_salary": 155000,
            "priority": 7,
            "patterns_json": ["canada"],
            "exclude_patterns_json": [],
            "ambiguous_city_json": {},
            "state_abbrev": null,
            "remote_only": true
          },
          {
            "id": "terr-remote-us",
            "user_id": "local-default",
            "slug": "remote_us",
            "label": "Remote - US",
            "country": "US",
            "currency": "USD",
            "min_base_salary": 165000,
            "priority": 8,
            "patterns_json": ["united states", "usa", "us"],
            "exclude_patterns_json": [],
            "ambiguous_city_json": {},
            "state_abbrev": null,
            "remote_only": true
          }
        ]
        """
        transport.enqueue(jsonString: savedJSON)
        let saved = await vm.saveTerritories()
        #expect(saved == true)
        let putReq = try #require(transport.recordedRequests.last)
        #expect(putReq.method == "PUT")
        #expect(putReq.url.path == "/api/v1/territories")
        let bodyData = try #require(putReq.body)
        let bodyObj = try #require(JSONSerialization.jsonObject(with: bodyData) as? [String: Any])
        let sent = try #require(bodyObj["territories"] as? [[String: Any]])

        let sentToronto = try #require(sent.first(where: { $0["slug"] as? String == "toronto" }))
        #expect(sentToronto["remote_only"] as? Bool == true)
        let sentRemote = try #require(sent.first(where: { $0["slug"] as? String == "remote_canada" }))
        #expect(sentRemote["remote_only"] as? Bool == true)
        #expect(sentRemote["country"] as? String == "CA")
        #expect(sentRemote["min_base_salary"] as? Int == 155000)
        #expect(sentRemote["state_abbrev"] == nil)
        let sentRemoteUS = try #require(sent.first(where: { $0["slug"] as? String == "remote_us" }))
        #expect(sentRemoteUS["remote_only"] as? Bool == true)
        #expect(sentRemoteUS["country"] as? String == "US")
        #expect(sentRemoteUS["currency"] as? String == "USD")
        #expect(sentRemoteUS["min_base_salary"] as? Int == 165000)
        #expect(sentRemoteUS["priority"] as? Int == 8)
        #expect(sentRemoteUS["state_abbrev"] == nil)
        #expect(vm.drafts.allSatisfy { $0.remoteOnly })
    }

    @Test("Workplace badges render Remote and Hybrid only")
    func workplaceBadgeRules() throws {
        let decoder = OutwallJSONCoding.makeDecoder()
        let remote = try decoder.decode(
            JobSummaryResponse.self,
            from: Data(TestFixtures.jobSummaryJSON(workplaceType: "remote").utf8)
        )
        let hybrid = try decoder.decode(
            JobSummaryResponse.self,
            from: Data(TestFixtures.jobSummaryJSON(workplaceType: "hybrid").utf8)
        )
        let onsite = try decoder.decode(
            JobSummaryResponse.self,
            from: Data(TestFixtures.jobSummaryJSON(workplaceType: "onsite").utf8)
        )
        let unset = try decoder.decode(
            JobSummaryResponse.self,
            from: Data(TestFixtures.jobSummaryJSON(workplaceType: nil).utf8)
        )

        #expect(remote.workplaceType == "remote")
        #expect(hybrid.workplaceType == "hybrid")
        #expect(WorkplaceBadge.label(for: remote.workplaceType) == "Remote")
        #expect(WorkplaceBadge.label(for: hybrid.workplaceType) == "Hybrid")
        #expect(WorkplaceBadge.label(for: onsite.workplaceType) == nil)
        #expect(WorkplaceBadge.label(for: unset.workplaceType) == nil)
        #expect(WorkplaceBadge.label(for: nil) == nil)
    }
}
