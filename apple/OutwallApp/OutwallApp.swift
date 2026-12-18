import OutwallCore
import OutwallUI
import SwiftUI
@preconcurrency import UserNotifications

#if os(iOS)
import BackgroundTasks
import UIKit
#endif

@main
struct OutwallApp: App {
    #if os(macOS)
    @NSApplicationDelegateAdaptor(OutwallAppDelegate.self) private var appDelegate
    #elseif os(iOS)
    @UIApplicationDelegateAdaptor(OutwallAppDelegate.self) private var appDelegate
    #endif

    @State private var environment = AppEnvironment()

    var body: some Scene {
        WindowGroup("Outwall Scout HQ", id: "main") {
            RootSplitView(environment: environment)
                .onAppear {
                    appDelegate.bind(environment: environment)
                    environment.startPeriodicGreenPolling()
                    #if os(iOS)
                    Self.scheduleBackgroundRefresh()
                    #endif
                }
        }
        .commands {
            CommandGroup(replacing: .newItem) {}
            CommandMenu("Scout HQ") {
                Button("Refresh Flares") {
                    Task { await environment.refreshAll() }
                }
                .keyboardShortcut("r", modifiers: .command)

                Button("Launch Expedition") {
                    environment.isLaunchExpeditionPresented = true
                }
                .keyboardShortcut("e", modifiers: [.command, .shift])

                Divider()

                Button("Green Flares") {
                    environment.activeDestination = .inbox(.green)
                    Task { await environment.inbox.selectBucket(.green) }
                }
                .keyboardShortcut("1", modifiers: .command)

                Button("Amber Flares") {
                    environment.activeDestination = .inbox(.amber)
                    Task { await environment.inbox.selectBucket(.amber) }
                }
                .keyboardShortcut("2", modifiers: .command)

                Button("Saved") {
                    environment.activeDestination = .inbox(.saved)
                    Task { await environment.inbox.selectBucket(.saved) }
                }
                .keyboardShortcut("3", modifiers: .command)

                Button("Applied") {
                    environment.activeDestination = .inbox(.applied)
                    Task { await environment.inbox.selectBucket(.applied) }
                }
                .keyboardShortcut("4", modifiers: .command)
            }
        }
        #if os(iOS)
        .backgroundTask(.appRefresh("com.outwall.app.refresh")) {
            Self.scheduleBackgroundRefresh()
            _ = await environment.refreshGreenSummaryAndNotify()
        }
        #endif

        #if os(macOS)
        MenuBarExtra {
            MenuBarQuickCheckView(environment: environment)
        } label: {
            HStack(spacing: 4) {
                Image(systemName: "flame.fill")
                if environment.menuBarGreenCount > 0 {
                    Text("\(environment.menuBarGreenCount)")
                        .monospacedDigit()
                }
            }
        }
        .menuBarExtraStyle(.window)
        #endif
    }

    #if os(iOS)
    nonisolated static func scheduleBackgroundRefresh() {
        let request = BGAppRefreshTaskRequest(identifier: "com.outwall.app.refresh")
        request.earliestBeginDate = Date(timeIntervalSinceNow: 15 * 60)
        try? BGTaskScheduler.shared.submit(request)
    }
    #endif
}
