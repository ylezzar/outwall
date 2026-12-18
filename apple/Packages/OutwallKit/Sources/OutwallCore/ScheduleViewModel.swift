import Foundation
import Observation
import OutwallAPI

public enum CronPreset: String, CaseIterable, Identifiable, Sendable {
    case daily8AM = "0 8 * * *"
    case twiceDaily = "0 8,18 * * *"
    case weekdays8AM = "0 8 * * 1-5"
    case every6Hours = "0 */6 * * *"

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .daily8AM: return "Daily 8 AM"
        case .twiceDaily: return "Twice Daily"
        case .weekdays8AM: return "Weekdays 8 AM"
        case .every6Hours: return "Every 6h"
        }
    }
}

/// Manages Slice 5 recurring expedition schedule and backend digest channel settings.
@MainActor
@Observable
public final class ScheduleViewModel {
    public private(set) var schedule: ScheduleResponse?
    public var enabled: Bool = false
    public var cronExpression: String = "0 8 * * *"
    public var timezone: String = TimeZone.current.identifier
    public var targetAllEnabledCompanies: Bool = true
    public var selectedCompanyIds: Set<String> = []
    public var maxBatch: Int = 50
    public var autoScore: Bool = true
    public var notifyEnabled: Bool = true
    public var notifyMinFlare: String = "green"

    public private(set) var isLoading: Bool = false
    public private(set) var isSaving: Bool = false
    public private(set) var isSendingTestNotification: Bool = false
    public var testNotificationResponse: TestNotificationResponse?
    public var errorMessage: String?
    public var saveConfirmation: String?

    private let client: any OutwallAPIClientProtocol

    public init(client: any OutwallAPIClientProtocol) {
        self.client = client
    }

    public func loadSchedule() async {
        isLoading = true
        errorMessage = nil
        defer { isLoading = false }

        do {
            let loaded = try await client.getSchedule()
            apply(loaded)
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    @discardableResult
    public func saveSchedule() async -> Bool {
        isSaving = true
        errorMessage = nil
        saveConfirmation = nil
        defer { isSaving = false }

        let companyIds: [String]? = targetAllEnabledCompanies || selectedCompanyIds.isEmpty
            ? nil
            : selectedCompanyIds.sorted()

        let request = ScheduleUpdateRequest(
            enabled: enabled,
            cronExpression: cronExpression.trimmingCharacters(in: .whitespacesAndNewlines),
            timezone: timezone.trimmingCharacters(in: .whitespacesAndNewlines),
            companyIds: companyIds,
            maxBatch: maxBatch,
            autoScore: autoScore,
            notifyEnabled: notifyEnabled,
            notifyMinFlare: notifyMinFlare
        )

        do {
            let saved = try await client.updateSchedule(request)
            apply(saved)
            self.saveConfirmation = "Schedule saved"
            return true
        } catch {
            self.errorMessage = error.localizedDescription
            return false
        }
    }

    public func sendTestNotification() async {
        isSendingTestNotification = true
        errorMessage = nil
        defer { isSendingTestNotification = false }

        do {
            self.testNotificationResponse = try await client.sendTestNotification()
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    private func apply(_ response: ScheduleResponse) {
        self.schedule = response
        self.enabled = response.enabled
        self.cronExpression = response.cronExpression
        self.timezone = response.timezone
        if let ids = response.companyIds, !ids.isEmpty {
            self.targetAllEnabledCompanies = false
            self.selectedCompanyIds = Set(ids)
        } else {
            self.targetAllEnabledCompanies = true
            self.selectedCompanyIds = []
        }
        self.maxBatch = response.maxBatch
        self.autoScore = response.autoScore
        self.notifyEnabled = response.notifyEnabled
        self.notifyMinFlare = response.notifyMinFlare
    }
}
