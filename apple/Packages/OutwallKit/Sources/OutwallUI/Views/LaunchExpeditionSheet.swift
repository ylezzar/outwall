import OutwallAPI
import OutwallCore
import SwiftUI

/// Modal sheet for configuring and launching an Expedition and inspecting funnel + queue telemetry.
public struct LaunchExpeditionSheet: View {
    @Bindable public var expeditionVM: ExpeditionViewModel
    public let companies: [CompanyResponse]
    @Environment(\.dismiss) private var dismiss

    public init(expeditionVM: ExpeditionViewModel, companies: [CompanyResponse]) {
        self.expeditionVM = expeditionVM
        self.companies = companies
    }

    public var body: some View {
        NavigationStack {
            Form {
                Section("Target Sources") {
                    Toggle("All Enabled Companies", isOn: $expeditionVM.targetAllEnabledCompanies)

                    if !expeditionVM.targetAllEnabledCompanies {
                        ForEach(companies.filter(\.enabled)) { company in
                            Toggle(company.name, isOn: Binding(
                                get: { expeditionVM.selectedCompanyIds.contains(company.id) },
                                set: { enabled in
                                    if enabled {
                                        expeditionVM.selectedCompanyIds.insert(company.id)
                                    } else {
                                        expeditionVM.selectedCompanyIds.remove(company.id)
                                    }
                                }
                            ))
                        }
                    }
                }

                Section("Run Options") {
                    Stepper(
                        "Max Batch: \(expeditionVM.maxBatch)",
                        value: $expeditionVM.maxBatch,
                        in: 5...200,
                        step: 5
                    )
                    .monospacedDigit()

                    Toggle("Auto-score new roles in background", isOn: $expeditionVM.autoScore)
                }

                if let error = expeditionVM.errorMessage {
                    Section {
                        Text(error)
                            .foregroundStyle(OutwallTheme.crimson)
                            .font(.callout)
                    }
                }

                if let latest = expeditionVM.latestExpedition {
                    Section("Latest Expedition Telemetry") {
                        telemetryGrid(latest)

                        if !latest.errors.isEmpty {
                            VStack(alignment: .leading, spacing: 6) {
                                Text("Source Errors")
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(OutwallTheme.crimson)
                                ForEach(latest.errors.keys.sorted(), id: \.self) { company in
                                    Text("\(company): \(latest.errors[company] ?? "")")
                                        .font(.caption)
                                        .foregroundStyle(OutwallTheme.crimson)
                                }
                            }
                        }
                    }
                }

                Section("Background Scoring Queue") {
                    ScoringQueueBannerView(
                        queue: expeditionVM.queueStatus,
                        isMutating: expeditionVM.isMutatingQueue,
                        onScoreAll: { await expeditionVM.scoreAllPending() },
                        onPause: { await expeditionVM.pauseQueue() },
                        onResume: { await expeditionVM.resumeQueue(resetCooldown: true) }
                    )
                }
            }
            .navigationTitle("Launch Expedition")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button {
                        Task { await expeditionVM.launchExpedition() }
                    } label: {
                        if expeditionVM.isLaunching {
                            ProgressView()
                        } else {
                            Text("Launch")
                        }
                    }
                    .disabled(expeditionVM.isLaunching)
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 520, minHeight: 500)
        #endif
    }

    private func telemetryGrid(_ expedition: ExpeditionResponse) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Status: \(expedition.status.capitalized)")
                    .font(.subheadline.weight(.semibold))
                Spacer()
                Text(expedition.triggerSource.uppercased())
                    .font(.caption2.weight(.bold))
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(OutwallTheme.surfaceElevated, in: Capsule())
            }

            LazyVGrid(columns: [
                GridItem(.flexible()),
                GridItem(.flexible()),
                GridItem(.flexible()),
            ], spacing: 10) {
                metricCell(label: "Fetched", value: expedition.rawFetched)
                metricCell(label: "Unseen", value: expedition.newUnseen)
                metricCell(label: "Territory", value: expedition.territoryMatched)
                metricCell(label: "Pre-Filtered", value: expedition.passedPreFilter)
                metricCell(label: "Salary Reject", value: expedition.salaryRejected)
                metricCell(label: "Ready Flare", value: expedition.readyForFlare)
            }

            if expedition.queuedForScoring > 0 {
                Text("Queued \(expedition.queuedForScoring) role(s) for background Flare scoring.")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.emerald)
            }
        }
        .padding(.vertical, 4)
    }

    private func metricCell(label: String, value: Int) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label)
                .font(.caption2)
                .foregroundStyle(OutwallTheme.slateMuted)
            Text("\(value)")
                .font(.headline.monospacedDigit())
                .foregroundStyle(OutwallTheme.slateText)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(8)
        .background(OutwallTheme.surfaceElevated, in: RoundedRectangle(cornerRadius: 8))
    }
}
