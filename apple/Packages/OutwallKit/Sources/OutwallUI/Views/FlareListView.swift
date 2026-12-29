import OutwallAPI
import OutwallCore
import SwiftUI

/// Middle-column Flare inbox list with Territory/Company/Salary Status filters and iOS swipe actions.
public struct FlareListView: View {
    @Bindable public var inbox: FlareInboxViewModel
    public let onOpenGapSheet: () -> Void
    public let onOpenSettings: () -> Void
    public let onSelectJob: ((String) -> Void)?

    public init(
        inbox: FlareInboxViewModel,
        onOpenGapSheet: @escaping () -> Void,
        onOpenSettings: @escaping () -> Void,
        onSelectJob: ((String) -> Void)? = nil
    ) {
        self.inbox = inbox
        self.onOpenGapSheet = onOpenGapSheet
        self.onOpenSettings = onOpenSettings
        self.onSelectJob = onSelectJob
    }

    public var body: some View {
        VStack(spacing: 0) {
            filterBar

            if let error = inbox.errorMessage {
                HStack(spacing: 10) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(OutwallTheme.crimson)
                    Text(error)
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.slateText)
                        .lineLimit(2)
                    Spacer()
                    Button("Retry") {
                        Task { await inbox.loadJobs() }
                    }
                    .controlSize(.small)
                    Button("Settings") {
                        onOpenSettings()
                    }
                    .controlSize(.small)
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .background(OutwallTheme.crimson.opacity(0.14))
            }

            if inbox.isLoading && inbox.jobs.isEmpty {
                ProgressView("Loading Flares…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if inbox.jobs.isEmpty {
                ContentUnavailableView(
                    "No Flares in \(inbox.selectedBucket.title)",
                    systemImage: inbox.selectedBucket.systemImage,
                    description: Text(inbox.hasActiveFilters ? "Try clearing active filters." : "Launch an Expedition to discover new matching roles.")
                )
            } else {
                List(selection: $inbox.selectedJobId) {
                    ForEach(inbox.jobs) { job in
                        let floor = inbox.floorInfo(for: job)
                        let companyName = inbox.companies.first(where: { $0.id == job.companyId })?.name ?? job.companyId.capitalized
                        FlareRowView(
                            job: job,
                            companyName: companyName,
                            salaryLine: SalaryFormatter.summary(
                                for: job,
                                floorAmount: floor.amount,
                                floorCurrency: floor.currency
                            )
                        )
                        .contentShape(Rectangle())
                        .onTapGesture {
                            inbox.selectedJobId = job.id
                            onSelectJob?(job.id)
                        }
                        .tag(job.id)
                        #if os(iOS)
                        .swipeActions(edge: .leading, allowsFullSwipe: true) {
                            Button {
                                Task { await inbox.applyTriage(jobId: job.id, status: "saved") }
                            } label: {
                                Label("Save", systemImage: "bookmark.fill")
                            }
                            .tint(OutwallTheme.emerald)

                            Button {
                                Task { await inbox.applyTriage(jobId: job.id, status: "applied") }
                            } label: {
                                Label("Applied", systemImage: "checkmark.seal.fill")
                            }
                            .tint(.blue)
                        }
                        .swipeActions(edge: .trailing, allowsFullSwipe: true) {
                            Button(role: .destructive) {
                                Task { await inbox.applyTriage(jobId: job.id, status: "dismissed") }
                            } label: {
                                Label("Dismiss", systemImage: "xmark.circle.fill")
                            }
                        }
                        #endif
                        .contextMenu {
                            Button("Save") {
                                Task { await inbox.applyTriage(jobId: job.id, status: "saved") }
                            }
                            Button("Mark Applied") {
                                Task { await inbox.applyTriage(jobId: job.id, status: "applied") }
                            }
                            Button("Dismiss", role: .destructive) {
                                Task { await inbox.applyTriage(jobId: job.id, status: "dismissed") }
                            }
                            Divider()
                            Button("JD + Gap Sheet") {
                                inbox.selectedJobId = job.id
                                onOpenGapSheet()
                            }
                        }
                    }
                }
                .listStyle(.inset)
                .refreshable {
                    await inbox.loadJobs()
                }
            }
        }
        .navigationTitle("\(inbox.selectedBucket.title) (\(inbox.total))")
    }

    private var filterBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                Menu {
                    Button("All Territories") {
                        Task { await inbox.applyFilters(territoryId: .some(nil)) }
                    }
                    ForEach(inbox.territories) { territory in
                        Button(territory.label) {
                            Task { await inbox.applyFilters(territoryId: .some(territory.id)) }
                        }
                    }
                } label: {
                    filterChipLabel(
                        title: inbox.territories.first(where: { $0.id == inbox.selectedTerritoryId })?.label ?? "Territory",
                        active: inbox.selectedTerritoryId != nil
                    )
                }

                Menu {
                    Button("All Companies") {
                        Task { await inbox.applyFilters(companyId: .some(nil)) }
                    }
                    ForEach(inbox.companies) { company in
                        Button(company.name) {
                            Task { await inbox.applyFilters(companyId: .some(company.id)) }
                        }
                    }
                } label: {
                    filterChipLabel(
                        title: inbox.companies.first(where: { $0.id == inbox.selectedCompanyId })?.name ?? "Company",
                        active: inbox.selectedCompanyId != nil
                    )
                }

                Menu {
                    Button("All Salaries") {
                        Task { await inbox.applyFilters(salaryStatus: .some(nil)) }
                    }
                    ForEach(SalaryStatusFilter.allCases) { filter in
                        Button(filter.title) {
                            Task { await inbox.applyFilters(salaryStatus: .some(filter)) }
                        }
                    }
                } label: {
                    filterChipLabel(
                        title: inbox.selectedSalaryStatus?.title ?? "Salary Status",
                        active: inbox.selectedSalaryStatus != nil
                    )
                }

                Button {
                    Task { await inbox.applyFilters(hideLeetcode: !inbox.hideLeetcode) }
                } label: {
                    Text("Hide LeetCode")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(inbox.hideLeetcode ? OutwallTheme.violet : OutwallTheme.slateMuted)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(
                            inbox.hideLeetcode ? OutwallTheme.violet.opacity(0.14) : OutwallTheme.surfaceElevated,
                            in: Capsule()
                        )
                        .overlay(
                            Capsule().strokeBorder(
                                inbox.hideLeetcode ? OutwallTheme.violet.opacity(0.45) : OutwallTheme.border,
                                lineWidth: 1
                            )
                        )
                }
                .buttonStyle(.plain)

                if inbox.hasActiveFilters {
                    Button("Clear") {
                        Task { await inbox.clearFilters() }
                    }
                    .font(.caption.weight(.medium))
                    .foregroundStyle(OutwallTheme.amber)
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
        }
        .background(OutwallTheme.surface)
        .overlay(alignment: .bottom) {
            Divider().background(OutwallTheme.border)
        }
    }

    private func filterChipLabel(title: String, active: Bool) -> some View {
        HStack(spacing: 4) {
            Text(title)
            Image(systemName: "chevron.down")
                .font(.caption2)
        }
        .font(.caption.weight(.medium))
        .foregroundStyle(active ? OutwallTheme.emerald : OutwallTheme.slateMuted)
        .padding(.horizontal, 10)
        .padding(.vertical, 5)
        .background(
            (active ? OutwallTheme.emerald.opacity(0.14) : OutwallTheme.surfaceElevated),
            in: Capsule()
        )
        .overlay(
            Capsule().strokeBorder(active ? OutwallTheme.emerald.opacity(0.4) : OutwallTheme.border, lineWidth: 1)
        )
    }
}
