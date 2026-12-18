import CryptoKit
import Foundation
import Observation
import OutwallAPI

/// Quick-start presets for connecting to local, Tailscale, or self-hosted VPS Outwall servers.
public enum ServerPreset: String, CaseIterable, Identifiable, Sendable {
    case localhost
    case tailscale
    case vps

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .localhost: return "Localhost"
        case .tailscale: return "Tailscale"
        case .vps: return "Self-Hosted VPS"
        }
    }

    public var exampleURL: String {
        switch self {
        case .localhost: return "http://localhost:8000"
        case .tailscale: return "https://outwall.tailnet.ts.net"
        case .vps: return "https://outwall.example.com"
        }
    }
}

/// Result of validating and normalizing an Outwall server URL string.
public enum ServerURLValidationResult: Sendable, Equatable {
    case valid(url: URL, cleartextWarning: String?)
    case invalid(reason: String)
}

/// Result returned by `"Test Connection"` (`GET /health`).
public struct ConnectionTestResult: Sendable, Equatable {
    public let health: HealthResponse
    public let latencyMs: Int

    public init(health: HealthResponse, latencyMs: Int) {
        self.health = health
        self.latencyMs = latencyMs
    }
}

/// Manages configurable Outwall server connection profiles, URL validation, and Keychain tokens.
@MainActor
@Observable
public final class ServerConfigurationStore {
    public static let defaultURLString = "http://localhost:8000"

    private enum Keys {
        static let serverURL = "outwall.server.url"
        static let defaultUserId = "outwall.server.defaultUserId"
        static let pollingMinutes = "outwall.notifications.pollingMinutes"
        static let ntfyTopicURL = "outwall.notifications.ntfyTopicURL"
        static let resumeHeader = "outwall.resume.candidateHeader"
    }

    public private(set) var serverURL: URL
    public var urlInput: String
    public var cleartextWarning: String?
    public var validationError: String?
    public var bearerTokenInput: String = ""
    public private(set) var hasStoredBearerToken: Bool = false
    public private(set) var defaultUserId: String
    public var pollingIntervalMinutes: Int {
        didSet {
            let clamped = max(1, min(pollingIntervalMinutes, 120))
            if pollingIntervalMinutes != clamped {
                pollingIntervalMinutes = clamped
            }
            keyValueStore.set(String(pollingIntervalMinutes), forKey: Keys.pollingMinutes)
        }
    }
    public var ntfyTopicURLInput: String
    public var resumeHeader: CandidateHeaderInput
    public var resumeHeaderSavedMessage: String?

    public var isTestingConnection: Bool = false
    public var lastConnectionTest: ConnectionTestResult?
    public var connectionTestError: String?

    private let keyValueStore: any KeyValueStore
    private let secretStore: any SecretStore

    public init(
        keyValueStore: any KeyValueStore = UserDefaultsKeyValueStore(),
        secretStore: any SecretStore = KeychainSecretStore()
    ) {
        self.keyValueStore = keyValueStore
        self.secretStore = secretStore

        let savedRaw = keyValueStore.string(forKey: Keys.serverURL) ?? Self.defaultURLString
        let validated = Self.validateAndNormalize(savedRaw)
        switch validated {
        case .valid(let url, let warning):
            self.serverURL = url
            self.urlInput = url.absoluteString
            self.cleartextWarning = warning
        case .invalid:
            let fallback = URL(string: Self.defaultURLString)!
            self.serverURL = fallback
            self.urlInput = Self.defaultURLString
            self.cleartextWarning = nil
        }

        self.defaultUserId = keyValueStore.string(forKey: Keys.defaultUserId) ?? "local-default"
        let savedMinutes = Int(keyValueStore.string(forKey: Keys.pollingMinutes) ?? "5") ?? 5
        self.pollingIntervalMinutes = max(1, min(savedMinutes, 120))
        self.ntfyTopicURLInput = keyValueStore.string(forKey: Keys.ntfyTopicURL) ?? ""
        if let headerData = keyValueStore.data(forKey: Keys.resumeHeader),
           let decoded = try? JSONDecoder().decode(CandidateHeaderInput.self, from: headerData)
        {
            self.resumeHeader = decoded
        } else {
            self.resumeHeader = CandidateHeaderInput()
        }
        self.reloadTokenStatus()
    }

    /// Deterministic `(serverURL, defaultUserId)` partition key isolating caches and notification baselines.
    public var partitionKey: String {
        let digest = SHA256.hash(data: Data(serverURL.absoluteString.utf8))
        let urlHash = digest.map { String(format: "%02x", $0) }.joined().prefix(16)
        return "\(urlHash):\(defaultUserId)"
    }

    /// Currently persisted Keychain bearer token for `serverURL`, if any.
    public var currentBearerToken: String? {
        try? secretStore.readToken(account: tokenAccountKey(for: serverURL))
    }

    /// Validated optional ntfy topic URL for self-hosted real-time alert subscription.
    public var ntfyTopicURL: URL? {
        let trimmed = ntfyTopicURLInput.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              case .valid(let url, _) = Self.validateAndNormalize(trimmed)
        else {
            return nil
        }
        return url
    }

    /// Whether any local resume contact header field is populated.
    public var hasResumeHeader: Bool {
        [
            resumeHeader.fullName,
            resumeHeader.email,
            resumeHeader.phone,
            resumeHeader.location,
            resumeHeader.linkedin,
            resumeHeader.github,
            resumeHeader.website,
        ].contains { ($0?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false) }
    }

    /// Persist local resume contact header fields on-device (passed as `candidate_header` on PDF generation).
    public func saveResumeHeader(_ header: CandidateHeaderInput) {
        let cleaned = CandidateHeaderInput(
            fullName: Self.trimmedOrNil(header.fullName),
            email: Self.trimmedOrNil(header.email),
            phone: Self.trimmedOrNil(header.phone),
            location: Self.trimmedOrNil(header.location),
            linkedin: Self.trimmedOrNil(header.linkedin),
            github: Self.trimmedOrNil(header.github),
            website: Self.trimmedOrNil(header.website)
        )
        self.resumeHeader = cleaned
        if let data = try? JSONEncoder().encode(cleaned) {
            keyValueStore.set(data, forKey: Keys.resumeHeader)
        }
        self.resumeHeaderSavedMessage = "Contact header saved on this device"
    }

    private static func trimmedOrNil(_ value: String?) -> String? {
        guard let trimmed = value?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        return trimmed
    }

    /// Validate, normalize, and apply a server URL string without performing network I/O.
    @discardableResult
    public func applyServerURL(_ raw: String) -> Bool {
        switch Self.validateAndNormalize(raw) {
        case .valid(let normalized, let warning):
            self.serverURL = normalized
            self.urlInput = normalized.absoluteString
            self.cleartextWarning = warning
            self.validationError = nil
            self.lastConnectionTest = nil
            self.connectionTestError = nil
            keyValueStore.set(normalized.absoluteString, forKey: Keys.serverURL)
            reloadTokenStatus()
            return true
        case .invalid(let reason):
            self.validationError = reason
            return false
        }
    }

    /// Apply a preset server URL into the input field and validate it.
    public func selectPreset(_ preset: ServerPreset) {
        urlInput = preset.exampleURL
        _ = applyServerURL(preset.exampleURL)
    }

    /// Save or clear the optional reverse-proxy bearer token in Apple Keychain.
    public func saveBearerToken() throws {
        let trimmed = bearerTokenInput.trimmingCharacters(in: .whitespacesAndNewlines)
        let account = tokenAccountKey(for: serverURL)
        if trimmed.isEmpty {
            try secretStore.deleteToken(account: account)
            hasStoredBearerToken = false
        } else {
            try secretStore.saveToken(trimmed, account: account)
            hasStoredBearerToken = true
        }
    }

    /// Remove any stored Keychain bearer token for the active server URL.
    public func clearBearerToken() throws {
        bearerTokenInput = ""
        try secretStore.deleteToken(account: tokenAccountKey(for: serverURL))
        hasStoredBearerToken = false
    }

    /// Persist optional self-hosted ntfy topic URL in local preferences.
    public func saveNtfyTopicURL(_ raw: String) -> Bool {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty {
            ntfyTopicURLInput = ""
            keyValueStore.removeObject(forKey: Keys.ntfyTopicURL)
            validationError = nil
            return true
        }
        switch Self.validateAndNormalize(trimmed) {
        case .valid(let url, _):
            ntfyTopicURLInput = url.absoluteString
            keyValueStore.set(url.absoluteString, forKey: Keys.ntfyTopicURL)
            validationError = nil
            return true
        case .invalid(let reason):
            validationError = "Invalid ntfy URL: \(reason)"
            return false
        }
    }

    /// Verify connectivity against `GET /health` using the current URL input (without saving invalid URLs).
    @discardableResult
    public func testConnection(transport: any HTTPTransport = URLSessionTransport()) async -> ConnectionTestResult? {
        connectionTestError = nil
        let targetURL: URL
        switch Self.validateAndNormalize(urlInput) {
        case .valid(let normalized, let warning):
            targetURL = normalized
            cleartextWarning = warning
            validationError = nil
        case .invalid(let reason):
            validationError = reason
            connectionTestError = reason
            return nil
        }

        let token = bearerTokenInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            ? (try? secretStore.readToken(account: tokenAccountKey(for: targetURL)))
            : bearerTokenInput.trimmingCharacters(in: .whitespacesAndNewlines)

        let probeClient = OutwallAPIClient(baseURL: targetURL, bearerToken: token, transport: transport)
        isTestingConnection = true
        defer { isTestingConnection = false }

        let start = ContinuousClock.now
        do {
            let health = try await probeClient.health()
            let elapsed = start.duration(to: .now)
            let ms = Int(elapsed.components.seconds * 1000) + Int(elapsed.components.attoseconds / 1_000_000_000_000_000)
            let result = ConnectionTestResult(health: health, latencyMs: max(0, ms))
            self.lastConnectionTest = result
            self.defaultUserId = health.defaultUserId
            keyValueStore.set(health.defaultUserId, forKey: Keys.defaultUserId)
            return result
        } catch {
            self.lastConnectionTest = nil
            self.connectionTestError = error.localizedDescription
            return nil
        }
    }

    /// Pure validator & normalizer supporting localhost, Tailscale MagicDNS/CGNAT, and VPS URLs.
    public static func validateAndNormalize(_ raw: String) -> ServerURLValidationResult {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            return .invalid(reason: "Server URL cannot be empty.")
        }
        guard var components = URLComponents(string: trimmed) else {
            return .invalid(reason: "Malformed URL syntax.")
        }
        guard let scheme = components.scheme?.lowercased(), scheme == "http" || scheme == "https" else {
            return .invalid(reason: "URL scheme must be http:// or https://.")
        }
        components.scheme = scheme
        guard let host = components.host?.lowercased(), !host.isEmpty else {
            return .invalid(reason: "URL must include a valid host name or IP address.")
        }
        while components.path.hasSuffix("/") {
            components.path.removeLast()
        }
        guard let normalized = components.url else {
            return .invalid(reason: "Unable to construct normalized URL.")
        }

        let cleartextWarning: String?
        if scheme == "http" && !isTrustedLocalOrTailscaleHost(host) {
            cleartextWarning = "Unencrypted HTTP to a public host exposes job data and proxy tokens. Prefer HTTPS or Tailscale."
        } else {
            cleartextWarning = nil
        }

        return .valid(url: normalized, cleartextWarning: cleartextWarning)
    }

    /// Identify localhost, Bonjour `.local`, Tailscale `.ts.net`, and Tailscale CGNAT `100.64.0.0/10`.
    public static func isTrustedLocalOrTailscaleHost(_ host: String) -> Bool {
        let lower = host.lowercased()
        if lower == "localhost" || lower == "127.0.0.1" || lower == "::1" || lower == "[::1]" {
            return true
        }
        if lower.hasSuffix(".local") || lower.hasSuffix(".ts.net") {
            return true
        }
        let octets = lower.split(separator: ".").compactMap { Int($0) }
        if octets.count == 4, octets[0] == 100, (64...127).contains(octets[1]),
           (0...255).contains(octets[2]), (0...255).contains(octets[3])
        {
            return true
        }
        return false
    }

    private func reloadTokenStatus() {
        let token = try? secretStore.readToken(account: tokenAccountKey(for: serverURL))
        bearerTokenInput = token ?? ""
        hasStoredBearerToken = (token?.isEmpty == false)
    }

    private func tokenAccountKey(for url: URL) -> String {
        "server-token:\(url.absoluteString)"
    }
}
