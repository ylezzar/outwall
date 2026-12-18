import Foundation
import os
import Security

/// Persistence abstraction for non-secret client preferences and seen-ID caches.
public protocol KeyValueStore: Sendable {
    func string(forKey defaultName: String) -> String?
    func set(_ value: String?, forKey defaultName: String)
    func data(forKey defaultName: String) -> Data?
    func set(_ value: Data?, forKey defaultName: String)
    func removeObject(forKey defaultName: String)
}

/// `UserDefaults`-backed key-value store for macOS and iOS runtime persistence.
public final class UserDefaultsKeyValueStore: KeyValueStore, @unchecked Sendable {
    private let defaults: UserDefaults

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    public func string(forKey defaultName: String) -> String? {
        defaults.string(forKey: defaultName)
    }

    public func set(_ value: String?, forKey defaultName: String) {
        defaults.set(value, forKey: defaultName)
    }

    public func data(forKey defaultName: String) -> Data? {
        defaults.data(forKey: defaultName)
    }

    public func set(_ value: Data?, forKey defaultName: String) {
        defaults.set(value, forKey: defaultName)
    }

    public func removeObject(forKey defaultName: String) {
        defaults.removeObject(forKey: defaultName)
    }
}

/// Thread-safe in-memory store for deterministic offline unit tests.
public final class InMemoryKeyValueStore: KeyValueStore, @unchecked Sendable {
    private struct Storage {
        var strings: [String: String] = [:]
        var blobs: [String: Data] = [:]
    }

    private let storage = OSAllocatedUnfairLock(initialState: Storage())

    public init() {}

    public func string(forKey defaultName: String) -> String? {
        storage.withLock { $0.strings[defaultName] }
    }

    public func set(_ value: String?, forKey defaultName: String) {
        storage.withLock {
            if let value {
                $0.strings[defaultName] = value
            } else {
                $0.strings.removeValue(forKey: defaultName)
            }
        }
    }

    public func data(forKey defaultName: String) -> Data? {
        storage.withLock { $0.blobs[defaultName] }
    }

    public func set(_ value: Data?, forKey defaultName: String) {
        storage.withLock {
            if let value {
                $0.blobs[defaultName] = value
            } else {
                $0.blobs.removeValue(forKey: defaultName)
            }
        }
    }

    public func removeObject(forKey defaultName: String) {
        storage.withLock {
            $0.strings.removeValue(forKey: defaultName)
            $0.blobs.removeValue(forKey: defaultName)
        }
    }
}

/// Secret storage abstraction keeping optional reverse-proxy bearer tokens out of `UserDefaults`.
public protocol SecretStore: Sendable {
    func readToken(account: String) throws -> String?
    func saveToken(_ token: String, account: String) throws
    func deleteToken(account: String) throws
}

public enum SecretStoreError: Error, Sendable, Equatable, LocalizedError {
    case keychainFailure(OSStatus)
    case encodingFailure

    public var errorDescription: String? {
        switch self {
        case .keychainFailure(let status):
            return "Keychain operation failed with status \(status)."
        case .encodingFailure:
            return "Failed to encode or decode secret token."
        }
    }
}

/// Apple Keychain-backed secret store scoped by service identifier.
public struct KeychainSecretStore: SecretStore {
    public let service: String

    public init(service: String = "com.outwall.app.server-token") {
        self.service = service
    }

    public func readToken(account: String) throws -> String? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        if status == errSecItemNotFound {
            return nil
        }
        guard status == errSecSuccess else {
            throw SecretStoreError.keychainFailure(status)
        }
        guard let data = result as? Data,
              let token = String(data: data, encoding: .utf8)
        else {
            throw SecretStoreError.encodingFailure
        }
        return token
    }

    public func saveToken(_ token: String, account: String) throws {
        guard let data = token.data(using: .utf8) else {
            throw SecretStoreError.encodingFailure
        }
        let baseQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        let attributes: [String: Any] = [kSecValueData as String: data]
        let updateStatus = SecItemUpdate(baseQuery as CFDictionary, attributes as CFDictionary)
        if updateStatus == errSecSuccess {
            return
        }
        if updateStatus != errSecItemNotFound {
            throw SecretStoreError.keychainFailure(updateStatus)
        }

        var addQuery = baseQuery
        addQuery[kSecValueData as String] = data
        addQuery[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlock
        let addStatus = SecItemAdd(addQuery as CFDictionary, nil)
        guard addStatus == errSecSuccess else {
            throw SecretStoreError.keychainFailure(addStatus)
        }
    }

    public func deleteToken(account: String) throws {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw SecretStoreError.keychainFailure(status)
        }
    }
}

/// In-memory secret store for deterministic offline tests.
public final class InMemorySecretStore: SecretStore, @unchecked Sendable {
    private let tokens = OSAllocatedUnfairLock(initialState: [String: String]())

    public init() {}

    public func readToken(account: String) throws -> String? {
        tokens.withLock { $0[account] }
    }

    public func saveToken(_ token: String, account: String) throws {
        tokens.withLock { $0[account] = token }
    }

    public func deleteToken(account: String) throws {
        _ = tokens.withLock { $0.removeValue(forKey: account) }
    }
}
