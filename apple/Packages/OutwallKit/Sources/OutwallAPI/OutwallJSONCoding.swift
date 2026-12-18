import Foundation

/// Thread-safe JSON encoder/decoder configured for FastAPI's ISO-8601 fractional-second timestamps.
public enum OutwallJSONCoding {
    /// Create a configured `JSONDecoder` for Outwall API payloads.
    public static func makeDecoder() -> JSONDecoder {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .custom { decoder in
            let container = try decoder.singleValueContainer()
            let raw = try container.decode(String.self)
            if let date = parseISO8601Date(raw) {
                return date
            }
            throw DecodingError.dataCorruptedError(
                in: container,
                debugDescription: "Invalid ISO-8601 date string: \(raw)"
            )
        }
        return decoder
    }

    /// Create a configured `JSONEncoder` for Outwall API payloads.
    public static func makeEncoder() -> JSONEncoder {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .custom { date, encoder in
            var container = encoder.singleValueContainer()
            try container.encode(formatISO8601Date(date))
        }
        return encoder
    }

    /// Parse ISO-8601 timestamps with 0..9 fractional second digits and Z or numeric offsets.
    public static func parseISO8601Date(_ raw: String) -> Date? {
        let normalized = normalizeFractionalSeconds(raw)

        let fractionalFormatter = ISO8601DateFormatter()
        fractionalFormatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = fractionalFormatter.date(from: normalized) {
            return date
        }

        let standardFormatter = ISO8601DateFormatter()
        standardFormatter.formatOptions = [.withInternetDateTime]
        if let date = standardFormatter.date(from: normalized) {
            return date
        }

        // Handle naive UTC timestamps occasionally emitted without timezone offset.
        let naiveFormatter = DateFormatter()
        naiveFormatter.locale = Locale(identifier: "en_US_POSIX")
        naiveFormatter.timeZone = TimeZone(secondsFromGMT: 0)
        naiveFormatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss.SSS"
        if let date = naiveFormatter.date(from: normalized) {
            return date
        }
        naiveFormatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        return naiveFormatter.date(from: raw)
    }

    /// Format a `Date` in ISO-8601 UTC format with millisecond precision.
    public static func formatISO8601Date(_ date: Date) -> String {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter.string(from: date)
    }

    /// Normalize variable-length fractional seconds (e.g. 6-digit microseconds) to 3 digits for ISO8601DateFormatter.
    private static func normalizeFractionalSeconds(_ raw: String) -> String {
        guard let dotIndex = raw.firstIndex(of: ".") else {
            return raw
        }
        let afterDot = raw.index(after: dotIndex)
        var fractionEnd = afterDot
        while fractionEnd < raw.endIndex, raw[fractionEnd].isNumber {
            fractionEnd = raw.index(after: fractionEnd)
        }
        let digits = raw[afterDot..<fractionEnd]
        if digits.isEmpty {
            return raw
        }
        let padded = String(digits.prefix(3)).padding(toLength: 3, withPad: "0", startingAt: 0)
        return String(raw[..<afterDot]) + padded + String(raw[fractionEnd...])
    }
}
