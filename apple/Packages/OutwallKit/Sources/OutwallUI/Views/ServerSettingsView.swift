import OutwallAPI
import OutwallCore
import SwiftUI

/// Server connection, Keychain proxy token, recurring schedule, and local/remote notification settings.
public struct ServerSettingsView: View {
    @Bindable public var environment: AppEnvironment
    public var showDismissButton: Bool
    @Environment(\.dismiss) private var dismiss

    public init(environment: AppEnvironment, showDismissButton: Bool = true) {
        self.environment = environment
        self.showDismissButton = showDismissButton
    }

    public var body: some View {
        Form {
            serverConnectionSection
            resumeContactHeaderSection
            recurringScheduleSection
            localNotificationsSection
            remoteNotificationsSection
        }
        .navigationTitle("Settings")
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            if showDismissButton {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
        }
        .task {
            await environment.loadScheduleStatus()
        }
        #if os(macOS)
        .frame(minWidth: 540, minHeight: 580)
        #endif
    }

    private var serverConnectionSection: some View {
        Section("Outwall Server") {
            HStack(spacing: 8) {
                ForEach(ServerPreset.allCases) { preset in
                    Button(preset.title) {
                        environment.serverConfig.selectPreset(preset)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
            }

            TextField("Server URL (e.g. http://localhost:8000)", text: $environment.serverConfig.urlInput)
                .textFieldStyle(.roundedBorder)
                #if os(iOS)
                .textInputAutocapitalization(.never)
                .keyboardType(.URL)
                #endif
                .autocorrectionDisabled()

            if let warning = environment.serverConfig.cleartextWarning {
                Label(warning, systemImage: "exclamationmark.shield.fill")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.amber)
            }

            if let validationError = environment.serverConfig.validationError {
                Label(validationError, systemImage: "xmark.octagon.fill")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.crimson)
            }

            SecureField("Optional Proxy Bearer Token (Keychain)", text: $environment.serverConfig.bearerTokenInput)
                .textFieldStyle(.roundedBorder)

            HStack(spacing: 10) {
                Button("Save & Reconnect") {
                    if environment.serverConfig.applyServerURL(environment.serverConfig.urlInput) {
                        try? environment.serverConfig.saveBearerToken()
                        Task { await environment.applyServerConfigurationChanges() }
                    }
                }
                .buttonStyle(.borderedProminent)
                .tint(OutwallTheme.emerald)

                Button(environment.serverConfig.isTestingConnection ? "Testing…" : "Test Connection") {
                    Task { _ = await environment.serverConfig.testConnection() }
                }
                .disabled(environment.serverConfig.isTestingConnection)

                if environment.serverConfig.hasStoredBearerToken {
                    Button("Clear Token", role: .destructive) {
                        try? environment.serverConfig.clearBearerToken()
                    }
                }
            }

            if let result = environment.serverConfig.lastConnectionTest {
                VStack(alignment: .leading, spacing: 4) {
                    Label(
                        "Connected (\(result.latencyMs) ms) — \(result.health.status.uppercased())",
                        systemImage: "checkmark.circle.fill"
                    )
                    .foregroundStyle(OutwallTheme.emerald)
                    .font(.caption.weight(.semibold))

                    Text(
                        "DB: \(result.health.database) · User: \(result.health.defaultUserId) · Worker: \(result.health.workerStatus) · Scheduler: \(result.health.schedulerStatus)"
                    )
                    .font(.caption2.monospacedDigit())
                    .foregroundStyle(OutwallTheme.slateMuted)
                }
            } else if let testError = environment.serverConfig.connectionTestError {
                Label(testError, systemImage: "wifi.slash")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.crimson)
            }
        }
    }

    private var resumeContactHeaderSection: some View {
        Section("Resume Contact Header (Tailor PDF)") {
            TextField("Full Name (replaces 'Local Scout')", text: Binding(
                get: { environment.serverConfig.resumeHeader.fullName ?? "" },
                set: { environment.serverConfig.resumeHeader.fullName = $0 }
            ))
            TextField("Email", text: Binding(
                get: { environment.serverConfig.resumeHeader.email ?? "" },
                set: { environment.serverConfig.resumeHeader.email = $0 }
            ))
            #if os(iOS)
            .keyboardType(.emailAddress)
            .textInputAutocapitalization(.never)
            #endif
            TextField("Phone", text: Binding(
                get: { environment.serverConfig.resumeHeader.phone ?? "" },
                set: { environment.serverConfig.resumeHeader.phone = $0 }
            ))
            #if os(iOS)
            .keyboardType(.phonePad)
            #endif
            TextField("Location (e.g. Toronto, ON)", text: Binding(
                get: { environment.serverConfig.resumeHeader.location ?? "" },
                set: { environment.serverConfig.resumeHeader.location = $0 }
            ))
            TextField("LinkedIn URL", text: Binding(
                get: { environment.serverConfig.resumeHeader.linkedin ?? "" },
                set: { environment.serverConfig.resumeHeader.linkedin = $0 }
            ))
            #if os(iOS)
            .keyboardType(.URL)
            .textInputAutocapitalization(.never)
            #endif
            TextField("GitHub URL", text: Binding(
                get: { environment.serverConfig.resumeHeader.github ?? "" },
                set: { environment.serverConfig.resumeHeader.github = $0 }
            ))
            #if os(iOS)
            .keyboardType(.URL)
            .textInputAutocapitalization(.never)
            #endif
            TextField("Website URL", text: Binding(
                get: { environment.serverConfig.resumeHeader.website ?? "" },
                set: { environment.serverConfig.resumeHeader.website = $0 }
            ))
            #if os(iOS)
            .keyboardType(.URL)
            .textInputAutocapitalization(.never)
            #endif

            if let savedMsg = environment.serverConfig.resumeHeaderSavedMessage {
                Label(savedMsg, systemImage: "checkmark.circle.fill")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.emerald)
            }

            Button("Save Contact Header") {
                environment.serverConfig.saveResumeHeader(environment.serverConfig.resumeHeader)
            }
            .buttonStyle(.bordered)
        }
    }

    private var recurringScheduleSection: some View {
        Section("Recurring Expedition Schedule") {
            Toggle("Enable Scheduled Expeditions", isOn: $environment.schedule.enabled)

            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(CronPreset.allCases) { preset in
                        Button(preset.title) {
                            environment.schedule.cronExpression = preset.rawValue
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }
                }
            }

            TextField("5-field Cron (e.g. 0 8 * * *)", text: $environment.schedule.cronExpression)
                .textFieldStyle(.roundedBorder)
                #if os(iOS)
                .textInputAutocapitalization(.never)
                #endif
                .autocorrectionDisabled()

            TextField("IANA Timezone (e.g. America/Toronto)", text: $environment.schedule.timezone)
                .textFieldStyle(.roundedBorder)
                #if os(iOS)
                .textInputAutocapitalization(.never)
                #endif
                .autocorrectionDisabled()

            Stepper(
                "Max Batch: \(environment.schedule.maxBatch)",
                value: $environment.schedule.maxBatch,
                in: 5...200,
                step: 5
            )
            .monospacedDigit()

            Toggle("Auto-score newly unseen roles", isOn: $environment.schedule.autoScore)
            Toggle("Send server digest notifications", isOn: $environment.schedule.notifyEnabled)

            Picker("Digest Flare Threshold", selection: $environment.schedule.notifyMinFlare) {
                Text("Green Only").tag("green")
                Text("Green + Amber").tag("amber")
            }

            if let sched = environment.schedule.schedule {
                if let nextRun = sched.nextRunAt {
                    Text("Next run: \(nextRun.formatted(date: .abbreviated, time: .shortened))")
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(OutwallTheme.slateMuted)
                }
                if let lastStatus = sched.lastStatus {
                    Text("Last status: \(lastStatus)\(sched.lastError.map { " (\($0))" } ?? "")")
                        .font(.caption)
                        .foregroundStyle(lastStatus == "failed" ? OutwallTheme.crimson : OutwallTheme.slateMuted)
                }
            }

            if let error = environment.schedule.errorMessage {
                Label(error, systemImage: "exclamationmark.triangle.fill")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.crimson)
            }
            if let saved = environment.schedule.saveConfirmation {
                Label(saved, systemImage: "checkmark.circle.fill")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.emerald)
            }

            Button(environment.schedule.isSaving ? "Saving Schedule…" : "Save Schedule") {
                Task { _ = await environment.schedule.saveSchedule() }
            }
            .buttonStyle(.borderedProminent)
            .tint(OutwallTheme.emerald)
            .disabled(environment.schedule.isSaving)
        }
    }

    private var localNotificationsSection: some View {
        Section("Local Green Flare Alerts") {
            HStack {
                Text("Permission Status")
                Spacer()
                Text(environment.notificationStatus.rawValue.capitalized)
                    .foregroundStyle(
                        environment.notificationStatus == .authorized ? OutwallTheme.emerald : OutwallTheme.amber
                    )
            }

            if environment.notificationStatus != .authorized {
                Button("Enable Local Notifications") {
                    Task { await environment.requestNotificationPermission() }
                }
            }

            Stepper(
                "Polling Interval: \(environment.serverConfig.pollingIntervalMinutes) min",
                value: $environment.serverConfig.pollingIntervalMinutes,
                in: 1...60
            )
            .monospacedDigit()

            Text("iOS background refresh is scheduled opportunistically by iOS; enable self-hosted ntfy below for instant push alerts.")
                .font(.caption)
                .foregroundStyle(OutwallTheme.slateMuted)
        }
    }

    private var remoteNotificationsSection: some View {
        Section("Server & Remote Notifications") {
            if let sched = environment.schedule.schedule {
                HStack(spacing: 12) {
                    channelBadge("Webhook", configured: sched.notificationChannels.webhookConfigured)
                    channelBadge("ntfy", configured: sched.notificationChannels.ntfyConfigured)
                    channelBadge("Email", configured: sched.notificationChannels.emailConfigured)
                }
            } else {
                Text("Connect to inspect server-side Slice 5 notification adapters.")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.slateMuted)
            }

            Button(environment.schedule.isSendingTestNotification ? "Sending…" : "Send Test Notification") {
                Task { await environment.sendBackendTestNotification() }
            }
            .disabled(environment.schedule.isSendingTestNotification)

            if let testResp = environment.schedule.testNotificationResponse {
                ForEach(testResp.results, id: \.channel) { channel in
                    HStack {
                        Text(channel.channel.uppercased())
                            .font(.caption.weight(.semibold))
                        Spacer()
                        Text(channel.ok ? "Delivered" : (channel.error ?? channel.detail))
                            .font(.caption)
                            .foregroundStyle(channel.ok ? OutwallTheme.emerald : OutwallTheme.crimson)
                    }
                }
            }

            TextField("Optional Local ntfy Topic URL", text: $environment.serverConfig.ntfyTopicURLInput)
                .textFieldStyle(.roundedBorder)
                #if os(iOS)
                .textInputAutocapitalization(.never)
                .keyboardType(.URL)
                #endif
                .autocorrectionDisabled()

            Button("Apply ntfy Listener") {
                if environment.serverConfig.saveNtfyTopicURL(environment.serverConfig.ntfyTopicURLInput) {
                    Task {
                        await environment.ntfySubscriber.startListening(
                            topicURL: environment.serverConfig.ntfyTopicURL,
                            bearerToken: environment.serverConfig.currentBearerToken
                        )
                    }
                }
            }
        }
    }

    private func channelBadge(_ name: String, configured: Bool) -> some View {
        Label(name, systemImage: configured ? "checkmark.circle.fill" : "circle.dashed")
            .font(.caption.weight(.medium))
            .foregroundStyle(configured ? OutwallTheme.emerald : OutwallTheme.slateMuted)
    }
}
