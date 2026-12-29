import Foundation
import Observation
import OutwallAPI

/// State and triage actions for the multiplatform `NavigationSplitView` Flare inbox.
@MainActor
@Observable
public final class FlareInboxViewModel {
    public var selectedBucket: FlareInboxBucket = .green
    public private(set) var jobs: [JobSummaryResponse] = []
    public private(set) var total: Int = 0
    public private(set) var offset: Int = 0
    public let limit: Int = 50
    public var selectedJobId: String?

    public var selectedTerritoryId: String?
    public var selectedCompanyId: String?
    public var selectedSalaryStatus: SalaryStatusFilter?
    public var hideLeetcode: Bool = false
    public var searchText: String = ""

    public private(set) var companies: [CompanyResponse] = []
    public private(set) var territories: [TerritoryResponse] = []
    public private(set) var isLoading: Bool = false
    public var errorMessage: String?
    public var toastMessage: String?

    private let client: any OutwallAPIClientProtocol
    private var searchDebounceTask: Task<Void, Never>?

    public init(client: any OutwallAPIClientProtocol) {
        self.client = client
    }

    public var selectedJob: JobSummaryResponse? {
        guard let selectedJobId else { return nil }
        return jobs.first { $0.id == selectedJobId }
    }

    public var hasActiveFilters: Bool {
        selectedTerritoryId != nil
            || selectedCompanyId != nil
            || selectedSalaryStatus != nil
            || hideLeetcode
            || !searchText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    /// Lookup regional floor details for list rows using cached territories.
    public func floorInfo(for job: JobSummaryResponse) -> (amount: Int?, currency: String?) {
        guard let territoryId = job.matchedTerritoryId,
              let territory = territories.first(where: { $0.id == territoryId || $0.slug == territoryId })
        else {
            return (nil, nil)
        }
        return (territory.minBaseSalary, territory.currency)
    }

    /// Load companies and territories used in inbox filters and Launch Expedition.
    public func loadReferenceData() async {
        do {
            async let fetchedCompanies = client.listCompanies(enabled: nil)
            async let fetchedTerritories = client.listTerritories()
            let (comp, terr) = try await (fetchedCompanies, fetchedTerritories)
            self.companies = comp
            self.territories = terr
        } catch {
            // Non-fatal; inbox list can still render while reference pickers fall back to IDs.
        }
    }

    /// Switch inbox bucket, reset pagination, and reload from backend.
    public func selectBucket(_ bucket: FlareInboxBucket) async {
        selectedBucket = bucket
        offset = 0
        await loadJobs()
    }

    /// Apply territory, company, salary status, or LeetCode filter, resetting `offset = 0`.
    public func applyFilters(
        territoryId: String?? = nil,
        companyId: String?? = nil,
        salaryStatus: SalaryStatusFilter?? = nil,
        hideLeetcode: Bool? = nil
    ) async {
        if let territoryId {
            selectedTerritoryId = territoryId
        }
        if let companyId {
            selectedCompanyId = companyId
        }
        if let salaryStatus {
            selectedSalaryStatus = salaryStatus
        }
        if let hideLeetcode {
            self.hideLeetcode = hideLeetcode
        }
        offset = 0
        await loadJobs()
    }

    /// Clear all active filters back to defaults and reload from `offset = 0`.
    public func clearFilters() async {
        selectedTerritoryId = nil
        selectedCompanyId = nil
        selectedSalaryStatus = nil
        hideLeetcode = false
        searchText = ""
        offset = 0
        await loadJobs()
    }

    /// Schedule a debounced reload when search text changes in the UI.
    public func scheduleDebouncedSearch(delayNanoseconds: UInt64 = 250_000_000) {
        searchDebounceTask?.cancel()
        searchDebounceTask = Task { [weak self] in
            do {
                try await Task.sleep(nanoseconds: delayNanoseconds)
            } catch {
                return
            }
            guard let self, !Task.isCancelled else { return }
            self.offset = 0
            await self.loadJobs()
        }
    }

    /// Load jobs for the current bucket and active filters.
    public func loadJobs(resetOffset: Bool = false) async {
        if resetOffset {
            offset = 0
        }
        isLoading = true
        errorMessage = nil
        defer { isLoading = false }

        let query = selectedBucket.makeQuery(
            territoryId: selectedTerritoryId,
            companyId: selectedCompanyId,
            salaryStatus: selectedSalaryStatus,
            requiresLeetcode: hideLeetcode ? false : nil,
            search: searchText,
            limit: limit,
            offset: offset
        )

        do {
            let response = try await client.listJobs(query: query)
            self.jobs = response.items
            self.total = response.total
            if let currentId = selectedJobId, response.items.contains(where: { $0.id == currentId }) {
                // Keep existing selection when still present.
            } else {
                self.selectedJobId = response.items.first?.id
            }
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Optimistically update `triage_status` via `PATCH /api/v1/jobs/{id}/status` with rollback on failure.
    @discardableResult
    public func applyTriage(jobId: String, status: String) async -> Bool {
        guard let index = jobs.firstIndex(where: { $0.id == jobId }) else {
            return false
        }

        let snapshotJobs = jobs
        let snapshotTotal = total
        let snapshotSelection = selectedJobId

        let shouldRemoveFromBucket: Bool
        switch selectedBucket {
        case .green, .amber:
            shouldRemoveFromBucket = (status != "scored")
        case .saved:
            shouldRemoveFromBucket = (status != "saved")
        case .applied:
            shouldRemoveFromBucket = (status != "applied")
        case .red:
            shouldRemoveFromBucket = (status == "dismissed")
        }

        if shouldRemoveFromBucket {
            jobs.remove(at: index)
            total = max(0, total - 1)
            if selectedJobId == jobId {
                if jobs.indices.contains(index) {
                    selectedJobId = jobs[index].id
                } else {
                    selectedJobId = jobs.last?.id
                }
            }
        } else {
            jobs[index].triageStatus = status
        }

        errorMessage = nil
        do {
            _ = try await client.updateJobStatus(
                id: jobId,
                request: JobStatusUpdateRequest(
                    triageStatus: status,
                    notes: nil,
                    appliedTailorSessionId: nil
                )
            )
            toastMessage = "Marked as \(status)"
            return true
        } catch {
            // Deterministic rollback to pre-mutation snapshot.
            jobs = snapshotJobs
            total = snapshotTotal
            selectedJobId = snapshotSelection
            errorMessage = error.localizedDescription
            return false
        }
    }

    /// Select the next job in the list (`j` / `↓`).
    public func selectNextJob() {
        guard !jobs.isEmpty else { return }
        guard let currentId = selectedJobId,
              let idx = jobs.firstIndex(where: { $0.id == currentId })
        else {
            selectedJobId = jobs.first?.id
            return
        }
        let next = min(jobs.count - 1, idx + 1)
        selectedJobId = jobs[next].id
    }

    /// Select the previous job in the list (`k` / `↑`).
    public func selectPreviousJob() {
        guard !jobs.isEmpty else { return }
        guard let currentId = selectedJobId,
              let idx = jobs.firstIndex(where: { $0.id == currentId })
        else {
            selectedJobId = jobs.first?.id
            return
        }
        let prev = max(0, idx - 1)
        selectedJobId = jobs[prev].id
    }
}
