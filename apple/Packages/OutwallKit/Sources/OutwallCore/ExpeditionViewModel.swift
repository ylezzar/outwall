import Foundation
import Observation
import OutwallAPI

/// Coordinates Expedition launching, funnel telemetry, and live background scoring queue controls.
@MainActor
@Observable
public final class ExpeditionViewModel {
    public var selectedCompanyIds: Set<String> = []
    public var targetAllEnabledCompanies: Bool = true
    public var maxBatch: Int = 50
    public var autoScore: Bool = true

    public private(set) var isLaunching: Bool = false
    public private(set) var isMutatingQueue: Bool = false
    public private(set) var isCheckingSources: Bool = false
    public private(set) var isScoringExpedition: Bool = false
    public private(set) var isMutatingCompanies: Bool = false
    public private(set) var latestExpedition: ExpeditionResponse?
    public private(set) var lastScoreResponse: ExpeditionScoreResponse?
    public private(set) var recentExpeditions: [ExpeditionResponse] = []
    public private(set) var companies: [CompanyResponse] = []
    public private(set) var companyChecks: [String: CompanyCheckItem] = [:]
    public private(set) var queueStatus: ScoringQueueStatusResponse?
    public var errorMessage: String?

    public var onCompletedScoresAdvanced: (@MainActor () async -> Void)?
    public var onCompaniesChanged: (@MainActor () async -> Void)?

    private let client: any OutwallAPIClientProtocol
    private var lastCompletedInRun: Int = 0
    private var pollingTask: Task<Void, Never>?

    public init(client: any OutwallAPIClientProtocol) {
        self.client = client
    }

    /// Launch a manual Expedition with duplicate-submission guarding.
    @discardableResult
    public func launchExpedition() async -> ExpeditionResponse? {
        guard !isLaunching else { return nil }
        isLaunching = true
        errorMessage = nil
        defer { isLaunching = false }

        let companyIDs: [String]? = targetAllEnabledCompanies || selectedCompanyIds.isEmpty
            ? nil
            : selectedCompanyIds.sorted()

        let request = ExpeditionCreateRequest(
            companyIds: companyIDs,
            maxBatch: maxBatch,
            autoScore: autoScore
        )

        do {
            let response = try await client.launchExpedition(request)
            self.latestExpedition = response
            self.recentExpeditions.insert(response, at: 0)
            await refreshQueue()
            await onCompletedScoresAdvanced?()
            return response
        } catch {
            self.errorMessage = error.localizedDescription
            return nil
        }
    }

    /// Refresh recent expeditions, companies, and scoring queue status.
    public func refreshOverview() async {
        do {
            async let history = client.listExpeditions(limit: 15)
            async let queue = client.getScoringQueue()
            async let comps = client.listCompanies(enabled: nil)
            let (expeditions, queueState, companyList) = try await (history, queue, comps)
            self.recentExpeditions = expeditions
            if self.latestExpedition == nil {
                self.latestExpedition = expeditions.first
            }
            self.companies = companyList
            applyQueueUpdate(queueState)
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Run live source health checks (`POST /api/v1/companies/check`).
    public func checkSources(companyIds: [String]? = nil) async {
        guard !isCheckingSources else { return }
        isCheckingSources = true
        errorMessage = nil
        defer { isCheckingSources = false }
        do {
            let response = try await client.checkCompanies(companyIds: companyIds)
            var map = companyChecks
            for item in response.results {
                map[item.companyId] = item
            }
            self.companyChecks = map
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Toggle a company's enabled state (`PATCH /api/v1/companies/{id}`).
    public func toggleCompanyEnabled(_ company: CompanyResponse) async {
        guard !isMutatingCompanies else { return }
        isMutatingCompanies = true
        errorMessage = nil
        defer { isMutatingCompanies = false }
        do {
            let updated = try await client.updateCompany(
                id: company.id,
                request: CompanyUpdate(enabled: !company.enabled)
            )
            if let idx = companies.firstIndex(where: { $0.id == updated.id }) {
                companies[idx] = updated
            }
            await onCompaniesChanged?()
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Toggle a company's `requires_leetcode` flag (`PATCH /api/v1/companies/{id}`).
    public func toggleCompanyRequiresLeetcode(_ company: CompanyResponse) async {
        guard !isMutatingCompanies else { return }
        isMutatingCompanies = true
        errorMessage = nil
        defer { isMutatingCompanies = false }
        do {
            let updated = try await client.updateCompany(
                id: company.id,
                request: CompanyUpdate(requiresLeetcode: !company.requiresLeetcode)
            )
            if let idx = companies.firstIndex(where: { $0.id == updated.id }) {
                companies[idx] = updated
            }
            await onCompaniesChanged?()
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Add a tracked ATS company source (`POST /api/v1/companies`).
    @discardableResult
    public func addCompany(_ request: CompanyCreate) async -> Bool {
        guard !isMutatingCompanies else { return false }
        isMutatingCompanies = true
        errorMessage = nil
        defer { isMutatingCompanies = false }
        do {
            let created = try await client.createCompany(request)
            companies.append(created)
            companies.sort { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
            await onCompaniesChanged?()
            return true
        } catch {
            self.errorMessage = error.localizedDescription
            return false
        }
    }

    /// Delete a tracked ATS company (`DELETE /api/v1/companies/{id}`).
    public func deleteCompany(id: String) async {
        guard !isMutatingCompanies else { return }
        isMutatingCompanies = true
        errorMessage = nil
        defer { isMutatingCompanies = false }
        do {
            try await client.deleteCompany(id: id)
            companies.removeAll { $0.id == id }
            selectedCompanyIds.remove(id)
            await onCompaniesChanged?()
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Trigger synchronous chunked scoring for an expedition (`POST /api/v1/expeditions/{id}/score`).
    public func scoreExpedition(id: String, maxJobs: Int = 25) async {
        guard !isScoringExpedition else { return }
        isScoringExpedition = true
        errorMessage = nil
        defer { isScoringExpedition = false }
        do {
            let response = try await client.scoreExpedition(
                id: id,
                request: ExpeditionScoreRequest(maxJobs: maxJobs)
            )
            self.lastScoreResponse = response
            await refreshQueue()
            await onCompletedScoresAdvanced?()
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Retry failed queue items (`POST /api/v1/scoring/queue/retry-failed`).
    public func retryFailedQueue() async {
        guard !isMutatingQueue else { return }
        isMutatingQueue = true
        errorMessage = nil
        defer { isMutatingQueue = false }
        do {
            let response = try await client.retryFailedScoringQueue()
            applyQueueUpdate(response.queue)
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Fetch `GET /api/v1/scoring/queue` and notify inbox if `completed_in_run` advanced.
    public func refreshQueue() async {
        do {
            let status = try await client.getScoringQueue()
            let previousCompleted = lastCompletedInRun
            applyQueueUpdate(status)
            if status.completedInRun > previousCompleted {
                await onCompletedScoresAdvanced?()
            }
        } catch {
            // Do not overwrite launch errors during background queue ticks.
        }
    }

    /// Trigger `"Score All Pending"` (`POST /api/v1/scoring/score-all`).
    public func scoreAllPending() async {
        guard !isMutatingQueue else { return }
        isMutatingQueue = true
        errorMessage = nil
        defer { isMutatingQueue = false }
        do {
            let response = try await client.scoreAllPending()
            applyQueueUpdate(response.queue)
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Pause background scoring worker (`POST /api/v1/scoring/queue/pause`).
    public func pauseQueue() async {
        guard !isMutatingQueue else { return }
        isMutatingQueue = true
        errorMessage = nil
        defer { isMutatingQueue = false }
        do {
            let status = try await client.pauseScoringQueue()
            applyQueueUpdate(status)
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Resume background scoring worker (`POST /api/v1/scoring/queue/resume`).
    public func resumeQueue(resetCooldown: Bool = false) async {
        guard !isMutatingQueue else { return }
        isMutatingQueue = true
        errorMessage = nil
        defer { isMutatingQueue = false }
        do {
            let status = try await client.resumeScoringQueue(resetCooldown: resetCooldown)
            applyQueueUpdate(status)
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Start adaptive polling while the scoring queue is actively draining or cooling down.
    public func startAdaptiveQueuePolling(intervalNanoseconds: UInt64 = 5_000_000_000) {
        pollingTask?.cancel()
        pollingTask = Task { [weak self] in
            while !Task.isCancelled {
                do {
                    try await Task.sleep(nanoseconds: intervalNanoseconds)
                } catch {
                    return
                }
                guard let self, !Task.isCancelled else { return }
                let status = self.queueStatus?.status ?? "idle"
                if status == "running" || status == "cooling_down" || (self.queueStatus?.inFlightCount ?? 0) > 0 {
                    await self.refreshQueue()
                }
            }
        }
    }

    public func stopAdaptiveQueuePolling() {
        pollingTask?.cancel()
        pollingTask = nil
    }

    private func applyQueueUpdate(_ status: ScoringQueueStatusResponse) {
        self.queueStatus = status
        self.lastCompletedInRun = status.completedInRun
    }
}
