import Foundation
import Observation
import OutwallAPI
import OutwallCore

/// Primary top-level sections across iOS tabs and macOS/iPadOS sidebar.
public enum AppDestination: Hashable, Sendable {
    case inbox(FlareInboxBucket)
    case expeditions
    case territories
    case dossier
    case settings
}

/// Shared `@MainActor` application container wiring API client, ViewModels, notifications, and routing.
@MainActor
@Observable
public final class AppEnvironment {
    public var serverConfig: ServerConfigurationStore
    public let apiClient: OutwallAPIClient
    public var inbox: FlareInboxViewModel
    public var jobDetail: JobDetailViewModel
    public var expedition: ExpeditionViewModel
    public var territories: TerritoriesViewModel
    public var dossier: DossierViewModel
    public var schedule: ScheduleViewModel
    public var activeTailorVM: TailorResumeViewModel?
    public let notificationCenter: any NotificationCenterClient
    public let notificationCoordinator: GreenFlareNotificationCoordinator
    public let ntfySubscriber: NtfyRemoteNotificationSubscriber
    public let deepLinkRouter: DeepLinkRouter

    public var activeDestination: AppDestination = .inbox(.green)
    public var isGapSheetPresented: Bool = false
    public var isLaunchExpeditionPresented: Bool = false
    public var isSettingsPresented: Bool = false
    public var isTailorSheetPresented: Bool = false
    public var isTextInputFocused: Bool = false

    public var notificationStatus: NotificationAuthorizationStatus = .notDetermined
    public var menuBarGreenCount: Int = 0
    public var menuBarTopJobs: [JobSummaryResponse] = []

    private var menuBarPollingTask: Task<Void, Never>?

    public init(
        transport: any HTTPTransport = URLSessionTransport(),
        keyValueStore: any KeyValueStore = UserDefaultsKeyValueStore(),
        secretStore: any SecretStore = KeychainSecretStore(),
        notificationCenter: any NotificationCenterClient = SystemNotificationCenterClient(),
        streamTransport: any ByteLineStreamTransport = URLSessionLineStreamTransport()
    ) {
        let serverConfig = ServerConfigurationStore(
            keyValueStore: keyValueStore,
            secretStore: secretStore
        )
        let client = OutwallAPIClient(
            baseURL: serverConfig.serverURL,
            bearerToken: serverConfig.currentBearerToken,
            transport: transport
        )
        self.serverConfig = serverConfig
        self.apiClient = client
        self.inbox = FlareInboxViewModel(client: client)
        self.jobDetail = JobDetailViewModel(client: client)
        self.expedition = ExpeditionViewModel(client: client)
        self.territories = TerritoriesViewModel(client: client)
        self.dossier = DossierViewModel(client: client)
        self.schedule = ScheduleViewModel(client: client)
        self.notificationCenter = notificationCenter
        self.notificationCoordinator = GreenFlareNotificationCoordinator(
            client: client,
            notificationCenter: notificationCenter,
            keyValueStore: keyValueStore
        )
        self.ntfySubscriber = NtfyRemoteNotificationSubscriber(
            streamTransport: streamTransport,
            notificationCenter: notificationCenter
        )
        self.deepLinkRouter = DeepLinkRouter()

        self.expedition.onCompletedScoresAdvanced = { [weak self] in
            guard let self else { return }
            await self.inbox.loadJobs()
            await self.refreshGreenSummaryAndNotify()
        }
        self.expedition.onCompaniesChanged = { [weak self] in
            guard let self else { return }
            await self.inbox.loadReferenceData()
            await self.inbox.loadJobs()
            if let selectedId = self.inbox.selectedJobId {
                await self.jobDetail.loadJob(id: selectedId)
            }
        }
        self.territories.onTerritoriesSaved = { [weak self] in
            guard let self else { return }
            await self.inbox.loadReferenceData()
        }
    }

    /// Open Resume Tailoring Studio for a job.
    public func openTailorStudio(for job: JobDetailResponse) {
        let vm = TailorResumeViewModel(
            jobId: job.id,
            jobTitle: job.title,
            client: apiClient,
            initialHeader: serverConfig.resumeHeader,
            onHeaderChanged: { [weak self] updatedHeader in
                self?.serverConfig.saveResumeHeader(updatedHeader)
            }
        )
        vm.onJobMarkedApplied = { [weak self] in
            guard let self else { return }
            await self.inbox.loadJobs()
            await self.jobDetail.loadJob(id: job.id)
        }
        self.activeTailorVM = vm
        self.isTailorSheetPresented = true
    }

    /// Rebind the actor API client after changing server URL or Keychain bearer token.
    public func applyServerConfigurationChanges() async {
        await apiClient.updateConfiguration(
            baseURL: serverConfig.serverURL,
            bearerToken: serverConfig.currentBearerToken
        )
        await ntfySubscriber.startListening(
            topicURL: serverConfig.ntfyTopicURL,
            bearerToken: serverConfig.currentBearerToken
        )
        await refreshAll()
    }

    /// Initial load / foreground refresh across reference data, active inbox, queue, and notifications.
    public func refreshAll() async {
        await notificationCenter.registerCategories()
        notificationStatus = await notificationCenter.authorizationStatus()
        await inbox.loadReferenceData()
        await inbox.loadJobs()
        if let selectedId = inbox.selectedJobId {
            await jobDetail.loadJob(id: selectedId)
        }
        await expedition.refreshOverview()
        await refreshGreenSummaryAndNotify()
        expedition.startAdaptiveQueuePolling()
    }

    /// Poll Green Flares for menu-bar count and local notifications.
    @discardableResult
    public func refreshGreenSummaryAndNotify() async -> GreenFlareSyncOutcome? {
        do {
            let greenQuery = FlareInboxBucket.green.makeQuery(limit: 10, offset: 0)
            let greenList = try await apiClient.listJobs(query: greenQuery)
            self.menuBarGreenCount = greenList.total
            self.menuBarTopJobs = Array(greenList.items.prefix(5))
            return try await notificationCoordinator.syncOnce(
                partitionKey: serverConfig.partitionKey,
                territories: inbox.territories,
                companies: inbox.companies
            )
        } catch {
            return nil
        }
    }

    /// Start periodic menu-bar / foreground notification polling.
    public func startPeriodicGreenPolling() {
        menuBarPollingTask?.cancel()
        menuBarPollingTask = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                let minutes = max(1, self.serverConfig.pollingIntervalMinutes)
                do {
                    try await Task.sleep(nanoseconds: UInt64(minutes) * 60 * 1_000_000_000)
                } catch {
                    return
                }
                guard !Task.isCancelled else { return }
                _ = await self.refreshGreenSummaryAndNotify()
                await self.expedition.refreshQueue()
            }
        }
    }

    /// Request local notification permissions and register quick actions.
    public func requestNotificationPermission() async {
        _ = try? await notificationCenter.requestAuthorization()
        await notificationCenter.registerCategories()
        notificationStatus = await notificationCenter.authorizationStatus()
    }

    /// Load Slice 5 schedule & channel configuration flags (`GET /api/v1/schedule`).
    public func loadScheduleStatus() async {
        await schedule.loadSchedule()
    }

    /// Trigger backend `"Send Test Notification"` (`POST /api/v1/notifications/test`).
    public func sendBackendTestNotification() async {
        await schedule.sendTestNotification()
    }

    /// Consume and navigate to any pending deep link (`outwall://job/<id>` or APNs `userInfo`).
    public func handlePendingDeepLinkIfNeeded() async {
        guard let route = deepLinkRouter.consumePendingRoute() else { return }
        switch route {
        case .bucket(let bucket):
            activeDestination = .inbox(bucket)
            await inbox.selectBucket(bucket)
        case .job(let jobId):
            if let existing = inbox.jobs.first(where: { $0.id == jobId }) {
                activeDestination = .inbox(inbox.selectedBucket)
                inbox.selectedJobId = existing.id
                await jobDetail.loadJob(id: existing.id)
            } else {
                await jobDetail.loadJob(id: jobId)
                if let detail = jobDetail.detail {
                    let targetBucket: FlareInboxBucket = switch detail.triageStatus {
                    case "saved": .saved
                    case "applied": .applied
                    default:
                        switch detail.flare {
                        case "amber": .amber
                        case "red": .red
                        default: .green
                        }
                    }
                    activeDestination = .inbox(targetBucket)
                    inbox.selectedBucket = targetBucket
                    await inbox.loadJobs(resetOffset: true)
                    inbox.selectedJobId = detail.id
                }
            }
            isGapSheetPresented = true
        }
    }
}
