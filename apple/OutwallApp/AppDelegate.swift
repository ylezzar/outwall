import Foundation
import OutwallCore
import OutwallUI
@preconcurrency import UserNotifications

#if os(macOS)
import AppKit

@MainActor
final class OutwallAppDelegate: NSObject, NSApplicationDelegate, UNUserNotificationCenterDelegate {
    private weak var environment: AppEnvironment?

    func bind(environment: AppEnvironment) {
        self.environment = environment
        UNUserNotificationCenter.current().delegate = self
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        UNUserNotificationCenter.current().delegate = self
    }

    func application(
        _ application: NSApplication,
        didReceiveRemoteNotification userInfo: [String: Any]
    ) {
        _ = environment?.deepLinkRouter.handle(userInfo: userInfo)
    }

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        [.banner, .sound, .list]
    }

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse
    ) async {
        let actionId = response.actionIdentifier
        let userInfo = response.notification.request.content.userInfo
        let jobId = userInfo["job_id"] as? String
        let postingURL = (userInfo["url"] as? String).flatMap(URL.init(string:))

        await MainActor.run {
            guard let environment else { return }
            if actionId == GreenFlareNotificationCoordinator.saveActionIdentifier, let jobId {
                Task { _ = await environment.inbox.applyTriage(jobId: jobId, status: "saved") }
            } else if actionId == GreenFlareNotificationCoordinator.openPostingActionIdentifier, let postingURL {
                NSWorkspace.shared.open(postingURL)
            } else {
                _ = environment.deepLinkRouter.handle(userInfo: userInfo)
                NSApp.activate(ignoringOtherApps: true)
            }
        }
    }
}

#elseif os(iOS)
import UIKit

@MainActor
final class OutwallAppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    private weak var environment: AppEnvironment?

    func bind(environment: AppEnvironment) {
        self.environment = environment
        UNUserNotificationCenter.current().delegate = self
    }

    func application(
        _ application: UIApplication,
        didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil
    ) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func application(
        _ application: UIApplication,
        didReceiveRemoteNotification userInfo: [AnyHashable: Any],
        fetchCompletionHandler completionHandler: @escaping (UIBackgroundFetchResult) -> Void
    ) {
        Task { @MainActor in
            let handled = environment?.deepLinkRouter.handle(userInfo: userInfo) ?? false
            _ = await environment?.refreshGreenSummaryAndNotify()
            completionHandler(handled ? .newData : .noData)
        }
    }

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        [.banner, .sound, .list]
    }

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse
    ) async {
        let actionId = response.actionIdentifier
        let userInfo = response.notification.request.content.userInfo
        let jobId = userInfo["job_id"] as? String
        let postingURL = (userInfo["url"] as? String).flatMap(URL.init(string:))

        await MainActor.run {
            guard let environment else { return }
            if actionId == GreenFlareNotificationCoordinator.saveActionIdentifier, let jobId {
                Task { _ = await environment.inbox.applyTriage(jobId: jobId, status: "saved") }
            } else if actionId == GreenFlareNotificationCoordinator.openPostingActionIdentifier, let postingURL {
                UIApplication.shared.open(postingURL)
            } else {
                _ = environment.deepLinkRouter.handle(userInfo: userInfo)
            }
        }
    }
}
#endif
