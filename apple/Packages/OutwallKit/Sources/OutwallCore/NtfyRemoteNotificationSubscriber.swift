import Foundation
import os

/// Injectable line-stream transport enabling 100% offline ntfy JSON/SSE stream testing.
public protocol ByteLineStreamTransport: Sendable {
    func lines(for url: URL, headers: [String: String]) async throws -> AsyncThrowingStream<String, Error>
}

/// Production `URLSession.bytes(for:)` line stream transport.
public struct URLSessionLineStreamTransport: ByteLineStreamTransport {
    private let session: URLSession

    public init(session: URLSession = .shared) {
        self.session = session
    }

    public func lines(for url: URL, headers: [String: String]) async throws -> AsyncThrowingStream<String, Error> {
        var request = URLRequest(url: url)
        for (key, value) in headers {
            request.setValue(value, forHTTPHeaderField: key)
        }
        let (bytes, response) = try await session.bytes(for: request)
        if let http = response as? HTTPURLResponse, !(200...299).contains(http.statusCode) {
            throw NSError(
                domain: "OutwallNtfy",
                code: http.statusCode,
                userInfo: [NSLocalizedDescriptionKey: "ntfy stream returned HTTP \(http.statusCode)"]
            )
        }
        return AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    for try await line in bytes.lines {
                        continuation.yield(line)
                    }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in
                task.cancel()
            }
        }
    }
}

/// Mock stream transport emitting scripted lines for offline unit tests.
public final class MockLineStreamTransport: ByteLineStreamTransport, @unchecked Sendable {
    private let scriptedLines: [String]
    private let recordedURLs = OSAllocatedUnfairLock(initialState: [URL]())

    public init(lines: [String]) {
        self.scriptedLines = lines
    }

    public var requestedURLs: [URL] {
        recordedURLs.withLock { $0 }
    }

    public func lines(for url: URL, headers: [String: String]) async throws -> AsyncThrowingStream<String, Error> {
        recordedURLs.withLock { $0.append(url) }
        let items = scriptedLines
        return AsyncThrowingStream { continuation in
            for item in items {
                continuation.yield(item)
            }
            continuation.finish()
        }
    }
}

/// Parsed ntfy JSON event message.
public struct NtfyStreamMessage: Sendable, Codable, Equatable {
    public let id: String?
    public let event: String
    public let title: String?
    public let message: String?
    public let click: String?
    public let tags: [String]?

    public init(
        id: String? = nil,
        event: String,
        title: String? = nil,
        message: String? = nil,
        click: String? = nil,
        tags: [String]? = nil
    ) {
        self.id = id
        self.event = event
        self.title = title
        self.message = message
        self.click = click
        self.tags = tags
    }
}

/// Optional local-only ntfy JSON/SSE stream subscriber translating remote alerts into native notifications.
public actor NtfyRemoteNotificationSubscriber {
    private let streamTransport: any ByteLineStreamTransport
    private let notificationCenter: any NotificationCenterClient
    private var listenTask: Task<Void, Never>?

    public init(
        streamTransport: any ByteLineStreamTransport = URLSessionLineStreamTransport(),
        notificationCenter: any NotificationCenterClient
    ) {
        self.streamTransport = streamTransport
        self.notificationCenter = notificationCenter
    }

    /// Normalize a topic URL (e.g., `https://ntfy.sh/outwall-alerts`) to its `/json` stream endpoint.
    public static func jsonStreamURL(from topicURL: URL) -> URL {
        let path = topicURL.path
        if path.hasSuffix("/json") || path.hasSuffix("/sse") {
            return topicURL
        }
        return topicURL.appendingPathComponent("json")
    }

    /// Consume lines from an ntfy stream once (until EOF or cancellation) and return scheduled notification count.
    @discardableResult
    public func consumeStream(topicURL: URL, bearerToken: String? = nil) async throws -> Int {
        let streamURL = Self.jsonStreamURL(from: topicURL)
        var headers: [String: String] = ["Accept": "application/x-ndjson"]
        if let bearerToken, !bearerToken.isEmpty {
            headers["Authorization"] = "Bearer \(bearerToken)"
        }

        let lines = try await streamTransport.lines(for: streamURL, headers: headers)
        var scheduledCount = 0

        for try await rawLine in lines {
            if Task.isCancelled { break }
            if let payload = Self.parseLineToNotification(rawLine) {
                try await notificationCenter.schedule(payload)
                scheduledCount += 1
            }
        }
        return scheduledCount
    }

    /// Start background subscription task; safe to call repeatedly as settings change.
    public func startListening(topicURL: URL?, bearerToken: String? = nil) {
        listenTask?.cancel()
        listenTask = nil
        guard let topicURL else { return }
        listenTask = Task { [weak self] in
            guard let self else { return }
            _ = try? await self.consumeStream(topicURL: topicURL, bearerToken: bearerToken)
        }
    }

    public func stopListening() {
        listenTask?.cancel()
        listenTask = nil
    }

    /// Parse a single ntfy JSON or SSE `data:` line into a native notification payload when `event == "message"`.
    public static func parseLineToNotification(_ rawLine: String) -> LocalNotificationPayload? {
        var trimmed = rawLine.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        if trimmed.hasPrefix("data:") {
            trimmed = String(trimmed.dropFirst(5)).trimmingCharacters(in: .whitespacesAndNewlines)
        }
        guard let data = trimmed.data(using: .utf8),
              let event = try? JSONDecoder().decode(NtfyStreamMessage.self, from: data),
              event.event == "message"
        else {
            return nil
        }

        let title = (event.title?.isEmpty == false) ? event.title! : "Outwall Alert"
        let body = (event.message?.isEmpty == false) ? event.message! : "New Green Flare scored."
        var userInfo: [String: String] = ["bucket": FlareInboxBucket.green.rawValue]
        if let click = event.click, !click.isEmpty {
            userInfo["url"] = click
            if let clickURL = URL(string: click),
               case .job(let jobId) = OutwallRoute.parse(url: clickURL)
            {
                userInfo["job_id"] = jobId
            } else if let jobId = extractJobId(from: click) {
                userInfo["job_id"] = jobId
            }
        }

        return LocalNotificationPayload(
            identifier: "outwall.ntfy.\(event.id ?? UUID().uuidString)",
            title: title,
            subtitle: "Remote Alert",
            body: body,
            categoryIdentifier: GreenFlareNotificationCoordinator.categoryIdentifier,
            userInfo: userInfo
        )
    }

    private static func extractJobId(from urlString: String) -> String? {
        guard let components = URLComponents(string: urlString) else { return nil }
        if let queryJob = components.queryItems?.first(where: { $0.name == "job_id" })?.value,
           !queryJob.isEmpty
        {
            return queryJob
        }
        let parts = components.path.split(separator: "/").map(String.init)
        if let jobsIdx = parts.firstIndex(of: "jobs"), parts.indices.contains(jobsIdx + 1) {
            return parts[jobsIdx + 1]
        }
        return nil
    }
}
