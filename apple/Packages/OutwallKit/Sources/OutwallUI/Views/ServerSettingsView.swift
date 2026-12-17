import OutwallAPI
import OutwallCore
import SwiftUI

/// Server connection, Keychain proxy token, local notifications, and backend channel status view.
public struct ServerSettingsView: View {
    @Bindable public var environment: AppEnvironment
    @Environment(\.dismiss) private var dismiss

    public init(environment: AppEnvironment) {
        self.environment = environment
    }

    public var body: some View {
        NavigationStack {
            Form {
                serverConnectionSection
                localNotificationsSection
                remoteNotificationsSection
            }
            .navigationTitle("Server & Notifications")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
            .task {
                await environment.loadScheduleStatus()
            }
        }
        #if os(macOS)
        .frame(minWidth: 540, minHeight: 540)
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
            if let schedule = environment.scheduleResponse {
                HStack(spacing: 12) {
                    channelBadge("Webhook", configured: schedule.notificationChannels.webhookConfigured)
                    channelBadge("ntfy", configured: schedule.notificationChannels.ntfyConfigured)
                    channelBadge("Email", configured: schedule.notificationChannels.emailConfigured)
                }
            } else {
                Text("Connect to inspect server-side Slice 5 notification adapters.")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.slateMuted)
            }

            Button(environment.isSendingTestNotification ? "Sending…" : "Send Test Notification") {
                Task { await environment.sendBackendTestNotification() }
            }
            .disabled(environment.isSendingTestNotification)

            if let testResp = environment.testNotificationResponse {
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
