import Foundation
import Observation

/// Parsed deep-link destinations inside Outwall's Apple app.
public enum OutwallRoute: Sendable, Equatable {
    case job(id: String)
    case bucket(FlareInboxBucket)

    /// Parse `outwall://job/<id>` or `outwall://bucket/<bucket>` URLs.
    public static func parse(url: URL) -> OutwallRoute? {
        guard url.scheme?.lowercased() == "outwall" else {
            return nil
        }
        let host = url.host?.lowercased() ?? ""
        let pathParts = url.pathComponents.filter { $0 != "/" && !$0.isEmpty }

        switch host {
        case "job":
            guard let jobId = pathParts.first, !jobId.isEmpty else { return nil }
            return .job(id: jobId)
        case "bucket":
            guard let raw = pathParts.first?.lowercased(),
                  let bucket = FlareInboxBucket(rawValue: raw)
            else { return nil }
            return .bucket(bucket)
        default:
            // Also accept `outwall:///job/<id>` when host is omitted.
            if pathParts.count >= 2, pathParts[0].lowercased() == "job" {
                return .job(id: pathParts[1])
            }
            return nil
        }
    }

    /// Parse APNs or local notification `userInfo` dictionaries.
    public static func parse(userInfo: [AnyHashable: Any]) -> OutwallRoute? {
        if let jobId = userInfo["job_id"] as? String, !jobId.isEmpty {
            return .job(id: jobId)
        }
        if let rawURL = userInfo["deep_link"] as? String,
           let url = URL(string: rawURL),
           let route = parse(url: url)
        {
            return route
        }
        if let bucketRaw = userInfo["bucket"] as? String,
           let bucket = FlareInboxBucket(rawValue: bucketRaw.lowercased())
        {
            return .bucket(bucket)
        }
        return nil
    }
}

/// Observable router bridging URL schemes, APNs payloads, and notification taps into SwiftUI state.
@MainActor
@Observable
public final class DeepLinkRouter {
    public private(set) var pendingRoute: OutwallRoute?

    public init() {}

    public func enqueue(_ route: OutwallRoute) {
        pendingRoute = route
    }

    public func handle(url: URL) -> Bool {
        guard let route = OutwallRoute.parse(url: url) else {
            return false
        }
        pendingRoute = route
        return true
    }

    public func handle(userInfo: [AnyHashable: Any]) -> Bool {
        guard let route = OutwallRoute.parse(userInfo: userInfo) else {
            return false
        }
        pendingRoute = route
        return true
    }

    public func consumePendingRoute() -> OutwallRoute? {
        defer { pendingRoute = nil }
        return pendingRoute
    }
}
