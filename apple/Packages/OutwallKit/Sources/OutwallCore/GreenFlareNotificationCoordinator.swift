import Foundation
import OutwallAPI
import os
@preconcurrency import UserNotifications

/// Normalized notification permission status across `UNUserNotificationCenter` and test doubles.
public enum NotificationAuthorizationStatus: String, Sendable, Equatable {
    case notDetermined
    case authorized
    case denied
    case provisional
}

/// Platform-agnostic local notification descriptor produced by the coordinator.
public struct LocalNotificationPayload: Sendable, Equatable {
    public let identifier: String
    public let title: String
    public let subtitle: String?
    public let body: String
    public let categoryIdentifier: String
    public let userInfo: [String: String]

    public init(
        identifier: String,
        title: String,
        subtitle: String? = nil,
        body: String,
        categoryIdentifier: String = GreenFlareNotificationCoordinator.categoryIdentifier,
        userInfo: [String: String] = [:]
    ) {
        self.identifier = identifier
        self.title = title
        self.subtitle = subtitle
        self.body = body
        self.categoryIdentifier = categoryIdentifier
        self.userInfo = userInfo
    }
}

/// Injectable notification center client enabling 100% offline unit tests.
public protocol NotificationCenterClient: Sendable {
    func authorizationStatus() async -> NotificationAuthorizationStatus
    func requestAuthorization() async throws -> Bool
    func registerCategories() async
    func schedule(_ payload: LocalNotificationPayload) async throws
}

/// Production `UNUserNotificationCenter` wrapper for macOS and iOS.
public struct SystemNotificationCenterClient: NotificationCenterClient {
    public init() {}

    public func authorizationStatus() async -> NotificationAuthorizationStatus {
        let settings = await UNUserNotificationCenter.current().notificationSettings()
        switch settings.authorizationStatus {
        case .authorized:
            return .authorized
        case .denied:
            return .denied
        case .provisional:
            return .provisional
        #if os(iOS)
        case .ephemeral:
            return .provisional
        #endif
        case .notDetermined:
            return .notDetermined
        @unknown default:
            return .notDetermined
        }
    }

    public func requestAuthorization() async throws -> Bool {
        try await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])
    }

    public func registerCategories() async {
        let saveAction = UNNotificationAction(
            identifier: GreenFlareNotificationCoordinator.saveActionIdentifier,
            title: "Save",
            options: []
        )
        let openAction = UNNotificationAction(
            identifier: GreenFlareNotificationCoordinator.openPostingActionIdentifier,
            title: "Open Posting",
            options: [.foreground]
        )
        let category = UNNotificationCategory(
            identifier: GreenFlareNotificationCoordinator.categoryIdentifier,
            actions: [saveAction, openAction],
            intentIdentifiers: [],
            options: []
        )
        UNUserNotificationCenter.current().setNotificationCategories([category])
    }

    public func schedule(_ payload: LocalNotificationPayload) async throws {
        let content = UNMutableNotificationContent()
        content.title = payload.title
        if let subtitle = payload.subtitle {
            content.subtitle = subtitle
        }
        content.body = payload.body
        content.sound = .default
        content.categoryIdentifier = payload.categoryIdentifier
        content.userInfo = payload.userInfo

        let request = UNNotificationRequest(
            identifier: payload.identifier,
            content: content,
            trigger: nil
        )
        try await UNUserNotificationCenter.current().add(request)
    }
}

/// Thread-safe mock notification center for offline tests.
public final class MockNotificationCenterClient: NotificationCenterClient, @unchecked Sendable {
    private struct State {
        var status: NotificationAuthorizationStatus = .authorized
        var grantAuthorization: Bool = true
        var scheduled: [LocalNotificationPayload] = []
        var scheduleError: Error?
        var categoriesRegistered: Bool = false
    }

    private let state = OSAllocatedUnfairLock(initialState: State())

    public init() {}

    public var scheduledPayloads: [LocalNotificationPayload] {
        state.withLock { $0.scheduled }
    }

    public var categoriesRegistered: Bool {
        state.withLock { $0.categoriesRegistered }
    }

    public func setStatus(_ status: NotificationAuthorizationStatus) {
        state.withLock { $0.status = status }
    }

    public func setScheduleError(_ error: Error?) {
        state.withLock { $0.scheduleError = error }
    }

    public func authorizationStatus() async -> NotificationAuthorizationStatus {
        state.withLock { $0.status }
    }

    public func requestAuthorization() async throws -> Bool {
        state.withLock {
            if $0.grantAuthorization {
                $0.status = .authorized
            }
            return $0.grantAuthorization
        }
    }

    public func registerCategories() async {
        state.withLock { $0.categoriesRegistered = true }
    }

    public func schedule(_ payload: LocalNotificationPayload) async throws {
        try state.withLock {
            if let error = $0.scheduleError {
                throw error
            }
            $0.scheduled.append(payload)
        }
    }
}

/// Persisted baseline & seen Green Flare IDs partitioned by `(serverURL, defaultUserId)`.
public struct SeenGreenFlareStore: Sendable {
    private struct Record: Codable {
        var hasBaseline: Bool
        var seenIds: [String]
    }

    private let keyValueStore: any KeyValueStore
    private let keyPrefix = "outwall.notifications.seenGreenFlares."

    public init(keyValueStore: any KeyValueStore) {
        self.keyValueStore = keyValueStore
    }

    public func hasBaseline(for partitionKey: String) -> Bool {
        loadRecord(for: partitionKey)?.hasBaseline ?? false
    }

    public func seenIDs(for partitionKey: String) -> Set<String> {
        Set(loadRecord(for: partitionKey)?.seenIds ?? [])
    }

    public func saveBaseline(ids: [String], for partitionKey: String) {
        let record = Record(hasBaseline: true, seenIds: Array(Set(ids)).sorted())
        saveRecord(record, for: partitionKey)
    }

    public func markSeen(ids: [String], for partitionKey: String) {
        var existing = seenIDs(for: partitionKey)
        existing.formUnion(ids)
        let record = Record(hasBaseline: true, seenIds: Array(existing).sorted())
        saveRecord(record, for: partitionKey)
    }

    private func loadRecord(for partitionKey: String) -> Record? {
        guard let data = keyValueStore.data(forKey: keyPrefix + partitionKey) else {
            return nil
        }
        return try? JSONDecoder().decode(Record.self, from: data)
    }

    private func saveRecord(_ record: Record, for partitionKey: String) {
        guard let data = try? JSONEncoder().encode(record) else { return }
        keyValueStore.set(data, forKey: keyPrefix + partitionKey)
    }
}

/// Outcome returned by a Green Flare notification poll cycle.
public enum GreenFlareSyncOutcome: Sendable, Equatable {
    case seededBaseline(count: Int)
    case noNewFlares
    case notified(count: Int, coalesced: Bool)
}

/// Actor coordinating baseline seeding, deduplication, coalescing, and atomic seen-ID commits.
public actor GreenFlareNotificationCoordinator {
    public static let categoryIdentifier = "GREEN_FLARE_CATEGORY"
    public static let saveActionIdentifier = "SAVE_JOB"
    public static let openPostingActionIdentifier = "OPEN_POSTING"
    public static let individualNotificationThreshold = 3

    private let client: any OutwallAPIClientProtocol
    private let notificationCenter: any NotificationCenterClient
    private let seenStore: SeenGreenFlareStore

    public init(
        client: any OutwallAPIClientProtocol,
        notificationCenter: any NotificationCenterClient,
        keyValueStore: any KeyValueStore
    ) {
        self.client = client
        self.notificationCenter = notificationCenter
        self.seenStore = SeenGreenFlareStore(keyValueStore: keyValueStore)
    }

    public func syncOnce(
        partitionKey: String,
        territories: [TerritoryResponse] = [],
        companies: [CompanyResponse] = []
    ) async throws -> GreenFlareSyncOutcome {
        let query = FlareInboxBucket.green.makeQuery(limit: 100, offset: 0)
        let response = try await client.listJobs(query: query)
        let items = response.items

        if !seenStore.hasBaseline(for: partitionKey) {
            seenStore.saveBaseline(ids: items.map(\.id), for: partitionKey)
            return .seededBaseline(count: items.count)
        }

        let alreadySeen = seenStore.seenIDs(for: partitionKey)
        let newJobs = items.filter { !alreadySeen.contains($0.id) }
        guard !newJobs.isEmpty else {
            return .noNewFlares
        }

        let companyNames = Dictionary(uniqueKeysWithValues: companies.map { ($0.id, $0.name) })
        let territoryMap = Dictionary(uniqueKeysWithValues: territories.map { ($0.id, $0) })

        if newJobs.count <= Self.individualNotificationThreshold {
            for job in newJobs {
                let companyName = companyNames[job.companyId] ?? job.companyId.capitalized
                let territory = job.matchedTerritoryId.flatMap { territoryMap[$0] }
                let territoryLabel = territory?.label ?? job.matchedTerritory ?? job.locationRaw
                let scoreLabel = job.aiScore.map { "\($0)/100" } ?? "Scored"
                let salaryLine = SalaryFormatter.summary(
                    for: job,
                    floorAmount: territory?.minBaseSalary,
                    floorCurrency: territory?.currency
                )

                let payload = LocalNotificationPayload(
                    identifier: "outwall.green.\(job.id)",
                    title: "Green Flare: \(job.title)",
                    subtitle: "\(companyName) · \(scoreLabel)",
                    body: "\(territoryLabel) · \(salaryLine)",
                    categoryIdentifier: Self.categoryIdentifier,
                    userInfo: [
                        "job_id": job.id,
                        "url": job.url,
                        "bucket": FlareInboxBucket.green.rawValue,
                    ]
                )
                try await notificationCenter.schedule(payload)
            }
            seenStore.markSeen(ids: newJobs.map(\.id), for: partitionKey)
            return .notified(count: newJobs.count, coalesced: false)
        } else {
            let previewTitles = newJobs.prefix(3).map { job in
                let companyName = companyNames[job.companyId] ?? job.companyId.capitalized
                return "\(companyName): \(job.title)"
            }.joined(separator: " · ")

            let payload = LocalNotificationPayload(
                identifier: "outwall.green.digest.\(UUID().uuidString)",
                title: "\(newJobs.count) New Green Flares",
                subtitle: "Scout HQ Digest",
                body: previewTitles,
                categoryIdentifier: Self.categoryIdentifier,
                userInfo: [
                    "bucket": FlareInboxBucket.green.rawValue,
                    "job_id": newJobs[0].id,
                ]
            )
            try await notificationCenter.schedule(payload)
            seenStore.markSeen(ids: newJobs.map(\.id), for: partitionKey)
            return .notified(count: newJobs.count, coalesced: true)
        }
    }
}
