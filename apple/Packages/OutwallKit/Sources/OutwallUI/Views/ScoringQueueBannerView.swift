import OutwallAPI
import OutwallCore
import SwiftUI

/// Live background scoring queue status and controls surfaced in the sidebar and Expedition sheet.
public struct ScoringQueueBannerView: View {
    public let queue: ScoringQueueStatusResponse?
    public let isMutating: Bool
    public let onScoreAll: () async -> Void
    public let onPause: () async -> Void
    public let onResume: () async -> Void
    public let onRetryFailed: (() async -> Void)?

    public init(
        queue: ScoringQueueStatusResponse?,
        isMutating: Bool,
        onScoreAll: @escaping () async -> Void,
        onPause: @escaping () async -> Void,
        onResume: @escaping () async -> Void,
        onRetryFailed: (() async -> Void)? = nil
    ) {
        self.queue = queue
        self.isMutating = isMutating
        self.onScoreAll = onScoreAll
        self.onPause = onPause
        self.onResume = onResume
        self.onRetryFailed = onRetryFailed
    }

    public var body: some View {
        if let queue {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Circle()
                        .fill(statusColor(for: queue.status))
                        .frame(width: 8, height: 8)
                    Text("Queue: \(queue.status.replacingOccurrences(of: "_", with: " ").capitalized)")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(OutwallTheme.slateText)
                    Spacer()
                    if queue.pendingFlareBacklog > 0 {
                        Text("\(queue.pendingFlareBacklog) pending")
                            .font(.caption2.monospacedDigit())
                            .foregroundStyle(OutwallTheme.amber)
                    }
                }

                HStack(spacing: 10) {
                    Text("Queued \(queue.queuedCount)")
                    Text("In-flight \(queue.inFlightCount)")
                    if queue.failedCount > 0 {
                        Text("Failed \(queue.failedCount)")
                            .foregroundStyle(OutwallTheme.crimson)
                    }
                }
                .font(.caption2.monospacedDigit())
                .foregroundStyle(OutwallTheme.slateMuted)

                if let provider = queue.activeProvider, let model = queue.activeModel {
                    Text("\(provider) / \(model)")
                        .font(.caption2)
                        .foregroundStyle(OutwallTheme.slateMuted)
                        .lineLimit(1)
                }

                if let cooldown = queue.cooldownUntil {
                    Text("Cooling down until \(cooldown.formatted(date: .omitted, time: .shortened))")
                        .font(.caption2)
                        .foregroundStyle(OutwallTheme.amber)
                }

                HStack(spacing: 8) {
                    if queue.pendingFlareBacklog > 0 {
                        Button("Score All") {
                            Task { await onScoreAll() }
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(OutwallTheme.emerald)
                        .controlSize(.mini)
                        .disabled(isMutating)
                    }

                    if queue.paused {
                        Button("Resume") {
                            Task { await onResume() }
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)
                        .disabled(isMutating)
                    } else if queue.status == "running" || queue.status == "cooling_down" || queue.queuedCount > 0 {
                        Button("Pause") {
                            Task { await onPause() }
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)
                        .disabled(isMutating)
                    }

                    if queue.failedCount > 0, let onRetryFailed {
                        Button("Retry Failed") {
                            Task { await onRetryFailed() }
                        }
                        .buttonStyle(.bordered)
                        .tint(OutwallTheme.crimson)
                        .controlSize(.mini)
                        .disabled(isMutating)
                    }
                }
            }
            .padding(10)
            .background(OutwallTheme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10))
            .overlay(
                RoundedRectangle(cornerRadius: 10)
                    .strokeBorder(OutwallTheme.border, lineWidth: 1)
            )
        }
    }

    private func statusColor(for status: String) -> Color {
        switch status {
        case "running": return OutwallTheme.emerald
        case "cooling_down", "paused": return OutwallTheme.amber
        case "error": return OutwallTheme.crimson
        default: return OutwallTheme.slateMuted
        }
    }
}
