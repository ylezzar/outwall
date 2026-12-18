import OutwallAPI
import OutwallCore
import SwiftUI

#if os(macOS)
import AppKit
#endif

/// Shared macOS and iOS adaptive root: 5-tab `TabView` on compact iOS and `NavigationSplitView` on macOS/iPadOS.
public struct RootSplitView: View {
    @Bindable public var environment: AppEnvironment
    @FocusState private var isTextInputFocused: Bool
    @Environment(\.horizontalSizeClass) private var horizontalSizeClass
    @Environment(\.openURL) private var openURL

    #if os(iOS)
    @State private var selectedPhoneTab: PhoneTab = .flares
    @State private var phoneDetailJobId: String?
    #endif

    public init(environment: AppEnvironment) {
        self.environment = environment
    }

    public var body: some View {
        Group {
            #if os(iOS)
            if horizontalSizeClass == .compact {
                compactPhoneTabView
            } else {
                regularSplitView
            }
            #else
            regularSplitView
            #endif
        }
        .preferredColorScheme(.dark)
        .tint(OutwallTheme.emerald)
        .task {
            await environment.refreshAll()
            await environment.handlePendingDeepLinkIfNeeded()
        }
        .onChange(of: environment.inbox.selectedJobId) { _, newId in
            Task { await environment.jobDetail.loadJob(id: newId) }
        }
        .onChange(of: environment.deepLinkRouter.pendingRoute) { _, route in
            guard route != nil else { return }
            Task { await environment.handlePendingDeepLinkIfNeeded() }
        }
        .onChange(of: isTextInputFocused) { _, focused in
            environment.isTextInputFocused = focused
        }
        .onOpenURL { url in
            _ = environment.deepLinkRouter.handle(url: url)
        }
        .sheet(isPresented: $environment.isGapSheetPresented) {
            JobGapSheetView(
                detailVM: environment.jobDetail,
                inbox: environment.inbox,
                onOpenTailor: { job in
                    environment.openTailorStudio(for: job)
                }
            )
        }
        .sheet(isPresented: $environment.isLaunchExpeditionPresented) {
            LaunchExpeditionSheet(
                expeditionVM: environment.expedition,
                companies: environment.inbox.companies
            )
        }
        .sheet(isPresented: $environment.isSettingsPresented) {
            NavigationStack {
                ServerSettingsView(environment: environment, showDismissButton: true)
            }
        }
        .sheet(isPresented: $environment.isTailorSheetPresented) {
            if let tailorVM = environment.activeTailorVM {
                TailorResumeSheet(viewModel: tailorVM)
            }
        }
        #if os(macOS)
        .onKeyPress(phases: .down) { keyPress in
            handleMacKeyPress(keyPress)
        }
        #endif
    }

    #if os(iOS)
    private enum PhoneTab: Hashable {
        case flares
        case expeditions
        case territories
        case dossier
        case settings
    }

    private var compactPhoneTabView: some View {
        TabView(selection: $selectedPhoneTab) {
            NavigationStack {
                VStack(spacing: 0) {
                    bucketPickerBar
                    FlareListView(
                        inbox: environment.inbox,
                        onOpenGapSheet: { environment.isGapSheetPresented = true },
                        onOpenSettings: { selectedPhoneTab = .settings },
                        onSelectJob: { jobId in
                            phoneDetailJobId = jobId
                        }
                    )
                    .searchable(text: $environment.inbox.searchText, prompt: "Search title, location, team, JD")
                    .onChange(of: environment.inbox.searchText) { _, _ in
                        environment.inbox.scheduleDebouncedSearch()
                    }
                }
                .navigationDestination(item: $phoneDetailJobId) { jobId in
                    JobDetailView(
                        detailVM: environment.jobDetail,
                        inbox: environment.inbox,
                        isTextInputFocused: $isTextInputFocused,
                        onOpenGapSheet: { environment.isGapSheetPresented = true },
                        onOpenTailor: { job in
                            environment.openTailorStudio(for: job)
                        }
                    )
                    .task(id: jobId) {
                        await environment.jobDetail.loadJob(id: jobId)
                    }
                }
                .toolbar {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button {
                            environment.isLaunchExpeditionPresented = true
                        } label: {
                            Label("Launch", systemImage: "paperplane.fill")
                        }
                    }
                }
            }
            .tabItem {
                Label("Flares", systemImage: "flame.fill")
            }
            .tag(PhoneTab.flares)

            NavigationStack {
                ExpeditionsView(environment: environment)
            }
            .tabItem {
                Label("Expeditions", systemImage: "paperplane.fill")
            }
            .tag(PhoneTab.expeditions)

            NavigationStack {
                TerritoriesView(viewModel: environment.territories)
            }
            .tabItem {
                Label("Territories", systemImage: "map.fill")
            }
            .tag(PhoneTab.territories)

            NavigationStack {
                DossierView(viewModel: environment.dossier)
            }
            .tabItem {
                Label("Dossier", systemImage: "person.text.rectangle.fill")
            }
            .tag(PhoneTab.dossier)

            NavigationStack {
                ServerSettingsView(environment: environment, showDismissButton: false)
            }
            .tabItem {
                Label("Settings", systemImage: "gearshape.fill")
            }
            .tag(PhoneTab.settings)
        }
    }

    private var bucketPickerBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(FlareInboxBucket.allCases) { bucket in
                    let isSelected = environment.inbox.selectedBucket == bucket
                    Button {
                        Task { await environment.inbox.selectBucket(bucket) }
                    } label: {
                        Label(bucket.title, systemImage: bucket.systemImage)
                            .font(.caption.weight(.semibold))
                            .lineLimit(1)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .foregroundStyle(isSelected ? OutwallTheme.background : OutwallTheme.slateText)
                            .background(
                                isSelected ? OutwallTheme.emerald : OutwallTheme.surfaceElevated,
                                in: Capsule()
                            )
                    }
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
        }
        .background(OutwallTheme.surface)
    }
    #endif

    private var regularSplitView: some View {
        NavigationSplitView {
            sidebarView
        } content: {
            switch environment.activeDestination {
            case .inbox:
                FlareListView(
                    inbox: environment.inbox,
                    onOpenGapSheet: { environment.isGapSheetPresented = true },
                    onOpenSettings: { environment.activeDestination = .settings }
                )
                .searchable(text: $environment.inbox.searchText, prompt: "Search title, location, team, JD")
                .onChange(of: environment.inbox.searchText) { _, _ in
                    environment.inbox.scheduleDebouncedSearch()
                }
            case .expeditions:
                ExpeditionsView(environment: environment)
            case .territories:
                TerritoriesView(viewModel: environment.territories)
            case .dossier:
                DossierView(viewModel: environment.dossier)
            case .settings:
                ServerSettingsView(environment: environment, showDismissButton: false)
            }
        } detail: {
            if case .inbox = environment.activeDestination {
                JobDetailView(
                    detailVM: environment.jobDetail,
                    inbox: environment.inbox,
                    isTextInputFocused: $isTextInputFocused,
                    onOpenGapSheet: { environment.isGapSheetPresented = true },
                    onOpenTailor: { job in
                        environment.openTailorStudio(for: job)
                    }
                )
            } else {
                ContentUnavailableView(
                    "Scout HQ",
                    systemImage: "shield.lefthalf.filled",
                    description: Text("Manage Expeditions, Territories, Candidate Dossier, and Schedule Settings.")
                )
            }
        }
    }

    private var sidebarView: some View {
        List(selection: Binding<AppDestination?>(
            get: { environment.activeDestination },
            set: { dest in
                guard let dest else { return }
                environment.activeDestination = dest
                if case .inbox(let bucket) = dest {
                    Task { await environment.inbox.selectBucket(bucket) }
                }
            }
        )) {
            Section {
                ForEach(FlareInboxBucket.allCases.filter(\.isPrimary)) { bucket in
                    Label(bucket.title, systemImage: bucket.systemImage)
                        .tag(AppDestination.inbox(bucket))
                }
                Label(FlareInboxBucket.red.title, systemImage: FlareInboxBucket.red.systemImage)
                    .tag(AppDestination.inbox(.red))
            } header: {
                HStack(spacing: 8) {
                    WingMarkView(size: 16)
                    Text("Flare Inbox")
                }
            }

            Section("Command Center") {
                Label("Expeditions & Sources", systemImage: "paperplane.fill")
                    .tag(AppDestination.expeditions)
                Label("Territories & Floors", systemImage: "map.fill")
                    .tag(AppDestination.territories)
                Label("Dossier", systemImage: "person.text.rectangle.fill")
                    .tag(AppDestination.dossier)
                Label("Settings & Schedule", systemImage: "gearshape.fill")
                    .tag(AppDestination.settings)
            }

            Section("Queue & Quick Launch") {
                Button {
                    environment.isLaunchExpeditionPresented = true
                } label: {
                    Label("Launch Expedition", systemImage: "paperplane.fill")
                }

                ScoringQueueBannerView(
                    queue: environment.expedition.queueStatus,
                    isMutating: environment.expedition.isMutatingQueue,
                    onScoreAll: { await environment.expedition.scoreAllPending() },
                    onPause: { await environment.expedition.pauseQueue() },
                    onResume: { await environment.expedition.resumeQueue(resetCooldown: true) },
                    onRetryFailed: { await environment.expedition.retryFailedQueue() }
                )
                .listRowInsets(EdgeInsets(top: 6, leading: 6, bottom: 6, trailing: 6))
            }
        }
        .navigationTitle("Outwall")
        .toolbar {
            ToolbarItemGroup(placement: .automatic) {
                Button {
                    Task { await environment.refreshAll() }
                } label: {
                    Label("Refresh", systemImage: "arrow.clockwise")
                }

                Button {
                    environment.isLaunchExpeditionPresented = true
                } label: {
                    Label("Launch Expedition", systemImage: "paperplane.fill")
                }
            }
        }
    }

    #if os(macOS)
    private func handleMacKeyPress(_ press: KeyPress) -> KeyPress.Result {
        let appKitTextFocused = NSApp.keyWindow?.firstResponder is NSTextView
        let focused = isTextInputFocused || environment.isTextInputFocused || appKitTextFocused

        var modifiers: ShortcutModifiers = []
        if press.modifiers.contains(.command) { modifiers.insert(.command) }
        if press.modifiers.contains(.shift) { modifiers.insert(.shift) }
        if press.modifiers.contains(.option) { modifiers.insert(.option) }
        if press.modifiers.contains(.control) { modifiers.insert(.control) }

        let keyName: String
        switch press.key {
        case .downArrow: keyName = "downarrow"
        case .upArrow: keyName = "uparrow"
        default: keyName = press.characters
        }

        guard let action = KeyboardShortcutRouter.resolve(
            key: keyName,
            modifiers: modifiers,
            isTextInputFocused: focused
        ) else {
            return .ignored
        }

        switch action {
        case .nextJob:
            environment.inbox.selectNextJob()
        case .previousJob:
            environment.inbox.selectPreviousJob()
        case .saveJob:
            if let id = environment.inbox.selectedJobId {
                Task { await environment.inbox.applyTriage(jobId: id, status: "saved") }
            }
        case .markApplied:
            if let id = environment.inbox.selectedJobId {
                Task { await environment.inbox.applyTriage(jobId: id, status: "applied") }
            }
        case .dismissJob:
            if let id = environment.inbox.selectedJobId {
                Task { await environment.inbox.applyTriage(jobId: id, status: "dismissed") }
            }
        case .openPosting:
            if let urlStr = environment.inbox.selectedJob?.url, let url = URL(string: urlStr) {
                openURL(url)
            }
        case .openGapSheet:
            if environment.inbox.selectedJobId != nil {
                environment.isGapSheetPresented = true
            }
        case .refreshInbox:
            Task { await environment.refreshAll() }
        case .launchExpedition:
            environment.isLaunchExpeditionPresented = true
        case .selectBucket(let bucket):
            environment.activeDestination = .inbox(bucket)
            Task { await environment.inbox.selectBucket(bucket) }
        }
        return .handled
    }
    #endif
}
