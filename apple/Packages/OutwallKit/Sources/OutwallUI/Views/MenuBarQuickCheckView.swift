import OutwallAPI
import OutwallCore
import SwiftUI

#if os(macOS)
import AppKit

/// Compact macOS `MenuBarExtra` popover for rapid Green Flare checks and Expedition launching.
public struct MenuBarQuickCheckView: View {
    @Bindable public var environment: AppEnvironment
    @Environment(\.openWindow) private var openWindow
    @Environment(\.openURL) private var openURL

    public init(environment: AppEnvironment) {
        self.environment = environment
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                WingMarkView(size: 16)
                Text("Outwall Scout HQ")
                    .font(.headline)
                Spacer()
                Text("\(environment.menuBarGreenCount) Green")
                    .font(.caption.monospacedDigit().weight(.semibold))
                    .foregroundStyle(OutwallTheme.emerald)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 2)
                    .background(OutwallTheme.emerald.opacity(0.14), in: Capsule())
            }

            if let queue = environment.expedition.queueStatus {
                HStack(spacing: 6) {
                    Circle()
                        .fill(queue.status == "running" ? OutwallTheme.emerald : OutwallTheme.slateMuted)
                        .frame(width: 7, height: 7)
                    Text("Worker: \(queue.status)")
                        .font(.caption)
                    Spacer()
                    if queue.pendingFlareBacklog > 0 {
                        Text("\(queue.pendingFlareBacklog) pending")
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(OutwallTheme.amber)
                    }
                }
                .foregroundStyle(OutwallTheme.slateMuted)
            }

            Divider()

            if environment.menuBarTopJobs.isEmpty {
                Text("No unscored or unread Green Flares right now.")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.slateMuted)
                    .padding(.vertical, 6)
            } else {
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(environment.menuBarTopJobs) { job in
                        HStack(alignment: .top, spacing: 8) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(job.title)
                                    .font(.caption.weight(.semibold))
                                    .lineLimit(1)
                                Text("\(job.companyId.capitalized) • \(SalaryFormatter.summary(for: job))")
                                    .font(.caption2.monospacedDigit())
                                    .foregroundStyle(OutwallTheme.slateMuted)
                                    .lineLimit(1)
                            }
                            Spacer()
                            Button {
                                Task {
                                    _ = await environment.inbox.applyTriage(jobId: job.id, status: "saved")
                                    _ = await environment.refreshGreenSummaryAndNotify()
                                }
                            } label: {
                                Image(systemName: "bookmark")
                            }
                            .buttonStyle(.borderless)
                            .help("Save Flare")

                            Button {
                                _ = environment.deepLinkRouter.handle(url: URL(string: "outwall://job/\(job.id)")!)
                                NSApp.activate(ignoringOtherApps: true)
                                openWindow(id: "main")
                            } label: {
                                Image(systemName: "arrow.up.forward.app")
                            }
                            .buttonStyle(.borderless)
                            .help("Open in Scout HQ")

                            if let url = URL(string: job.url) {
                                Button {
                                    openURL(url)
                                } label: {
                                    Image(systemName: "safari")
                                }
                                .buttonStyle(.borderless)
                                .help("Open ATS Posting")
                            }
                        }
                    }
                }
            }

            Divider()

            HStack(spacing: 8) {
                Button("Refresh Now") {
                    Task { await environment.refreshAll() }
                }
                .controlSize(.small)

                Button("Launch Expedition") {
                    environment.isLaunchExpeditionPresented = true
                    NSApp.activate(ignoringOtherApps: true)
                    openWindow(id: "main")
                }
                .controlSize(.small)

                Spacer()

                Button("Open HQ") {
                    NSApp.activate(ignoringOtherApps: true)
                    openWindow(id: "main")
                }
                .buttonStyle(.borderedProminent)
                .tint(OutwallTheme.emerald)
                .controlSize(.small)
            }
        }
        .padding(14)
        .frame(width: 340)
    }
}
#endif
