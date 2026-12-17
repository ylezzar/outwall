import Foundation

/// Structured errors surfaced by `OutwallAPIClient` across HTTP, decoding, and transport layers.
public enum OutwallAPIError: Error, Sendable, Equatable, LocalizedError {
    case invalidURL(String)
    case httpError(statusCode: Int, detail: String)
    case decodingError(String)
    case transportError(String)

    public var errorDescription: String? {
        switch self {
        case .invalidURL(let detail):
            return "Invalid server URL: \(detail)"
        case .httpError(let statusCode, let detail):
            return "HTTP \(statusCode): \(detail)"
        case .decodingError(let detail):
            return "Failed to decode server response: \(detail)"
        case .transportError(let detail):
            return detail
        }
    }

    /// Parse FastAPI `{"detail": "..."}` or Pydantic 422 `{"detail": [...]}` JSON error bodies.
    public static func extractDetail(from data: Data, fallbackStatus: Int) -> String {
        if let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            if let message = json["detail"] as? String, !message.isEmpty {
                return message
            }
            if let validationList = json["detail"] as? [[String: Any]] {
                let messages = validationList.compactMap { item -> String? in
                    guard let msg = item["msg"] as? String else { return nil }
                    if let loc = item["loc"] as? [Any], !loc.isEmpty {
                        let path = loc.map { "\($0)" }.joined(separator: ".")
                        return "\(path): \(msg)"
                    }
                    return msg
                }
                if !messages.isEmpty {
                    return messages.joined(separator: "; ")
                }
            }
        }
        if let text = String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines),
           !text.isEmpty
        {
            return text
        }
        return HTTPURLResponse.localizedString(forStatusCode: fallbackStatus)
    }
}
