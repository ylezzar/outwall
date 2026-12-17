import OutwallAPI
import OutwallCore
import SwiftUI

#if os(macOS)
import AppKit
#endif

/// Shared macOS and iOS `NavigationSplitView` Flare Inbox and Scout HQ command center.
public struct RootSplitView: View {
    @Bindable public var environment: AppEnvironment
    @FocusState private var isTextInputFocused: Bool
    @Environment(\.openURL) private var openURL

    public init(environment: AppEnvironment) {
        self.environment = environment
    }

    public var body: some View {
        NavigationSplitView {
            sidebarView
        } content: {
            FlareListView(
                inbox: environment.inbox,
                onOpenGapSheet: { environment.isGapSheetPresented = true },
                onOpenSettings: { environment.isSettingsPresented = true }
            )
            .searchable(text: $environment.inbox.searchText, prompt: "Search title, location, team, JD")
            .onChange(of: environment.inbox.searchText) { _, _ in
                environment.inbox.scheduleDebouncedSearch()
            }
        } detail: {
            JobDetailView(
                detailVM: environment.jobDetail,
                inbox: environment.inbox,
                isTextInputFocused: $isTextInputFocused,
                onOpenGapSheet: { environment.isGapSheetPresented = true }
            )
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
            JobGapSheetView(detailVM: environment.jobDetail, inbox: environment.inbox)
        }
        .sheet(isPresented: $environment.isLaunchExpeditionPresented) {
            LaunchExpeditionSheet(
                expeditionVM: environment.expedition,
                companies: environment.inbox.companies
            )
        }
        .sheet(isPresented: $environment.isSettingsPresented) {
            ServerSettingsView(environment: environment)
        }
        #if os(macOS)
        .onKeyPress(phases: .down) { keyPress in
            handleMacKeyPress(keyPress)
        }
        #endif
    }

    private var sidebarView: some View {
        List(selection: Binding<FlareInboxBucket?>(
            get: { environment.inbox.selectedBucket },
            set: { bucket in
                guard let bucket else { return }
                Task { await environment.inbox.selectBucket(bucket) }
            }
        )) {
            Section {
                ForEach(FlareInboxBucket.allCases.filter(\.isPrimary)) { bucket in
                    Label(bucket.title, systemImage: bucket.systemImage)
                        .tag(bucket)
                }
            } header: {
                HStack(spacing: 8) {
                    WingMarkView(size: 16)
                    Text("Scout HQ")
                }
            }

            Section("Archive") {
                Label(FlareInboxBucket.red.title, systemImage: FlareInboxBucket.red.systemImage)
                    .tag(FlareInboxBucket.red)
            }

            Section("Expedition & Queue") {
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
                    onResume: { await environment.expedition.resumeQueue(resetCooldown: true) }
                )
                .listRowInsets(EdgeInsets(top: 6, leading: 6, bottom: 6, trailing: 6))
            }

            Section("Connection") {
                Button {
                    environment.isSettingsPresented = true
                } label: {
                    Label(
                        environment.serverConfig.serverURL.host() ?? "Server Settings",
                        systemImage: "server.rack"
                    )
                }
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
            Task { await environment.inbox.selectBucket(bucket) }
        }
        return .handled
    }
    #endif
}
