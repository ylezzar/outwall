import OutwallAPI
import OutwallCore
import SwiftUI

/// Full Expeditions, Scoring Queue, and Company ATS Sources management workspace.
public struct ExpeditionsView: View {
    @Bindable public var environment: AppEnvironment
    @State private var isAddCompanyPresented: Bool = false

    public init(environment: AppEnvironment) {
        self.environment = environment
    }

    public var body: some View {
        List {
            if let error = environment.expedition.errorMessage {
                Section {
                    Label(error, systemImage: "exclamationmark.triangle.fill")
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.crimson)
                }
            }

            Section("Background Scoring Queue") {
                ScoringQueueBannerView(
                    queue: environment.expedition.queueStatus,
                    isMutating: environment.expedition.isMutatingQueue,
                    onScoreAll: { await environment.expedition.scoreAllPending() },
                    onPause: { await environment.expedition.pauseQueue() },
                    onResume: { await environment.expedition.resumeQueue(resetCooldown: true) },
                    onRetryFailed: { await environment.expedition.retryFailedQueue() }
                )
                .listRowInsets(EdgeInsets(top: 8, leading: 8, bottom: 8, trailing: 8))
            }

            Section("Run Expedition") {
                Button {
                    environment.isLaunchExpeditionPresented = true
                } label: {
                    Label("Configure & Launch Expedition", systemImage: "paperplane.fill")
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .buttonStyle(.borderedProminent)
                .tint(OutwallTheme.emerald)

                if let scoreResp = environment.expedition.lastScoreResponse {
                    Text("Scored \(scoreResp.scored) role(s): \(scoreResp.green) Green · \(scoreResp.amber) Amber · \(scoreResp.red) Red")
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(OutwallTheme.emerald)
                }
            }

            Section("Recent Expeditions") {
                if environment.expedition.recentExpeditions.isEmpty {
                    Text("No expeditions run yet.")
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.slateMuted)
                } else {
                    ForEach(environment.expedition.recentExpeditions) { exp in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Text(exp.startedAt.formatted(date: .abbreviated, time: .shortened))
                                    .font(.subheadline.weight(.semibold))
                                Spacer()
                                Text(exp.triggerSource.uppercased())
                                    .font(.caption2.weight(.bold))
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 2)
                                    .background(OutwallTheme.surfaceElevated, in: Capsule())
                            }

                            Text(
                                "Fetched \(exp.rawFetched) → Unseen \(exp.newUnseen) → Territory \(exp.territoryMatched) → Ready \(exp.readyForFlare)"
                            )
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(OutwallTheme.slateMuted)

                            if exp.readyForFlare > 0 {
                                Button(environment.expedition.isScoringExpedition ? "Scoring…" : "Score Pending") {
                                    Task { await environment.expedition.scoreExpedition(id: exp.id) }
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                                .disabled(environment.expedition.isScoringExpedition)
                            }

                            if !exp.errors.isEmpty {
                                ForEach(exp.errors.keys.sorted(), id: \.self) { company in
                                    Text("\(company): \(exp.errors[company] ?? "")")
                                        .font(.caption2)
                                        .foregroundStyle(OutwallTheme.crimson)
                                }
                            }
                        }
                        .padding(.vertical, 4)
                    }
                }
            }

            Section {
                ForEach(environment.expedition.companies) { company in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                HStack(spacing: 6) {
                                    Text(company.name)
                                        .font(.subheadline.weight(.semibold))
                                    if company.requiresLeetcode {
                                        LeetCodeBadgeView()
                                    }
                                }
                                Text("\(company.id) • \(company.connectorType)")
                                    .font(.caption)
                                    .foregroundStyle(OutwallTheme.slateMuted)
                            }
                            Spacer()
                            Toggle("", isOn: Binding(
                                get: { company.enabled },
                                set: { _ in
                                    Task { await environment.expedition.toggleCompanyEnabled(company) }
                                }
                            ))
                            .labelsHidden()
                        }

                        if let check = environment.expedition.companyChecks[company.id] {
                            HStack(spacing: 6) {
                                Image(systemName: check.ok ? "checkmark.circle.fill" : "xmark.octagon.fill")
                                    .foregroundStyle(check.ok ? OutwallTheme.emerald : OutwallTheme.crimson)
                                Text(check.ok ? "OK · \(check.sampleCount) sample jobs \(check.note)" : (check.error ?? "Check failed"))
                                    .font(.caption2)
                                    .foregroundStyle(check.ok ? OutwallTheme.emerald : OutwallTheme.crimson)
                            }
                        } else if let lastErr = company.lastError, !lastErr.isEmpty {
                            Text(lastErr)
                                .font(.caption2)
                                .foregroundStyle(OutwallTheme.crimson)
                        }
                    }
                    .swipeActions(edge: .trailing) {
                        Button(role: .destructive) {
                            Task { await environment.expedition.deleteCompany(id: company.id) }
                        } label: {
                            Label("Delete", systemImage: "trash")
                        }
                    }
                    .contextMenu {
                        Button("Check Source") {
                            Task { await environment.expedition.checkSources(companyIds: [company.id]) }
                        }
                        Button(company.requiresLeetcode ? "Remove LeetCode Tag" : "Mark LeetCode") {
                            Task { await environment.expedition.toggleCompanyRequiresLeetcode(company) }
                        }
                        Button("Delete", role: .destructive) {
                            Task { await environment.expedition.deleteCompany(id: company.id) }
                        }
                    }
                }
            } header: {
                HStack {
                    Text("Company ATS Sources")
                    Spacer()
                    Button(environment.expedition.isCheckingSources ? "Checking…" : "Check All") {
                        Task { await environment.expedition.checkSources() }
                    }
                    .font(.caption)
                    .disabled(environment.expedition.isCheckingSources)
                }
            }
        }
        .navigationTitle("Expeditions")
        .toolbar {
            ToolbarItemGroup(placement: .automatic) {
                Button {
                    isAddCompanyPresented = true
                } label: {
                    Label("Add Source", systemImage: "plus")
                }
                Button {
                    Task { await environment.expedition.refreshOverview() }
                } label: {
                    Label("Refresh", systemImage: "arrow.clockwise")
                }
            }
        }
        .refreshable {
            await environment.expedition.refreshOverview()
        }
        .task {
            await environment.expedition.refreshOverview()
        }
        .sheet(isPresented: $isAddCompanyPresented) {
            AddCompanySheet(expeditionVM: environment.expedition)
        }
    }
}

private struct AddCompanySheet: View {
    @Bindable var expeditionVM: ExpeditionViewModel
    @Environment(\.dismiss) private var dismiss

    @State private var id: String = ""
    @State private var name: String = ""
    @State private var connectorType: String = "greenhouse"
    @State private var configKey: String = "board_token"
    @State private var configValue: String = ""
    @State private var broadPortal: Bool = false
    @State private var requiresLeetcode: Bool = false

    private let connectorTypes = [
        "greenhouse", "lever", "ashby", "smartrecruiters", "workday", "apple", "amazon",
        "oracle_recruiting", "eightfold", "rippling", "comeet", "ukg_pro", "google_careers",
        "serpapi_google_jobs",
    ]

    var body: some View {
        NavigationStack {
            Form {
                Section("Company Identity") {
                    TextField("Slug ID (e.g. stripe)", text: $id)
                        #if os(iOS)
                        .textInputAutocapitalization(.never)
                        #endif
                        .autocorrectionDisabled()
                    TextField("Display Name (e.g. Stripe)", text: $name)
                    Picker("ATS Connector", selection: $connectorType) {
                        ForEach(connectorTypes, id: \.self) { type in
                            Text(type.capitalized).tag(type)
                        }
                    }
                    Toggle("Broad Portal (high volume)", isOn: $broadPortal)
                    Toggle("LeetCode Interviews", isOn: $requiresLeetcode)
                }

                Section("Connector Config") {
                    TextField("Config Key (e.g. board_token, slug, url)", text: $configKey)
                        #if os(iOS)
                        .textInputAutocapitalization(.never)
                        #endif
                        .autocorrectionDisabled()
                    TextField("Config Value", text: $configValue)
                        #if os(iOS)
                        .textInputAutocapitalization(.never)
                        #endif
                        .autocorrectionDisabled()
                }
            }
            .navigationTitle("Add ATS Source")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Add") {
                        let key = configKey.trimmingCharacters(in: .whitespacesAndNewlines)
                        let val = configValue.trimmingCharacters(in: .whitespacesAndNewlines)
                        let config: [String: JSONValue] = (!key.isEmpty && !val.isEmpty) ? [key: .string(val)] : [:]
                        let payload = CompanyCreate(
                            id: id.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
                            name: name.trimmingCharacters(in: .whitespacesAndNewlines),
                            connectorType: connectorType,
                            connectorConfigJson: config,
                            broadPortal: broadPortal,
                            requiresLeetcode: requiresLeetcode,
                            enabled: true
                        )
                        Task {
                            if await expeditionVM.addCompany(payload) {
                                dismiss()
                            }
                        }
                    }
                    .disabled(
                        id.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                            || name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                            || expeditionVM.isMutatingCompanies
                    )
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 440, minHeight: 360)
        #endif
    }
}
