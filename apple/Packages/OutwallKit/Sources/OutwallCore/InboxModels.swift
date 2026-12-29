import Foundation
import OutwallAPI

/// Primary and secondary Flare inbox buckets in `NavigationSplitView`.
public enum FlareInboxBucket: String, CaseIterable, Identifiable, Sendable {
    case green
    case amber
    case saved
    case applied
    case red

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .green: return "Green Flares"
        case .amber: return "Amber Flares"
        case .saved: return "Saved"
        case .applied: return "Applied"
        case .red: return "Red Flares"
        }
    }

    public var systemImage: String {
        switch self {
        case .green: return "flame.fill"
        case .amber: return "exclamationmark.triangle.fill"
        case .saved: return "bookmark.fill"
        case .applied: return "checkmark.seal.fill"
        case .red: return "xmark.octagon.fill"
        }
    }

    public var isPrimary: Bool {
        self != .red
    }

    /// Deterministic `GET /api/v1/jobs` query parameters for this bucket.
    public func makeQuery(
        territoryId: String? = nil,
        companyId: String? = nil,
        salaryStatus: SalaryStatusFilter? = nil,
        workplaceType: String? = nil,
        requiresLeetcode: Bool? = nil,
        search: String? = nil,
        limit: Int = 50,
        offset: Int = 0
    ) -> JobListQuery {
        let flare: String?
        let triageStatus: String?
        switch self {
        case .green:
            flare = "green"
            triageStatus = "scored"
        case .amber:
            flare = "amber"
            triageStatus = "scored"
        case .saved:
            flare = nil
            triageStatus = "saved"
        case .applied:
            flare = nil
            triageStatus = "applied"
        case .red:
            flare = "red"
            triageStatus = nil
        }
        return JobListQuery(
            triageStatus: triageStatus,
            flare: flare,
            salaryStatus: salaryStatus?.rawValue,
            workplaceType: workplaceType,
            requiresLeetcode: requiresLeetcode,
            companyId: companyId,
            territoryId: territoryId,
            search: search,
            limit: limit,
            offset: offset
        )
    }
}

/// Canonical pill label for a job's normalized `workplace_type`.
public enum WorkplaceBadge {
    public static func label(for workplaceType: String?) -> String? {
        switch workplaceType {
        case "remote": return "Remote"
        case "hybrid": return "Hybrid"
        default: return nil
        }
    }
}

/// Filter values matching backend `GET /api/v1/jobs?salary_status=...`.
public enum SalaryStatusFilter: String, CaseIterable, Identifiable, Sendable {
    case meetsFloor = "meets_floor"
    case straddlesFloor = "straddles_floor"
    case unlisted = "unlisted"
    case belowFloor = "below_floor"

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .meetsFloor: return "Meets Floor"
        case .straddlesFloor: return "Straddles Floor"
        case .unlisted: return "Salary unlisted"
        case .belowFloor: return "Below Floor"
        }
    }
}

/// Normalized macOS keyboard shortcut actions.
public enum TriageShortcutAction: Sendable, Equatable {
    case nextJob
    case previousJob
    case saveJob
    case markApplied
    case dismissJob
    case openPosting
    case openGapSheet
    case refreshInbox
    case launchExpedition
    case selectBucket(FlareInboxBucket)
}

/// Modifier flags normalized for cross-platform unit testing without AppKit dependencies.
public struct ShortcutModifiers: OptionSet, Sendable, Equatable {
    public let rawValue: Int

    public init(rawValue: Int) {
        self.rawValue = rawValue
    }

    public static let command = ShortcutModifiers(rawValue: 1 << 0)
    public static let shift = ShortcutModifiers(rawValue: 1 << 1)
    public static let option = ShortcutModifiers(rawValue: 1 << 2)
    public static let control = ShortcutModifiers(rawValue: 1 << 3)
}

/// Pure macOS shortcut resolver suppressing single-key triage while text input has focus.
public enum KeyboardShortcutRouter {
    public static func resolve(
        key: String,
        modifiers: ShortcutModifiers = [],
        isTextInputFocused: Bool
    ) -> TriageShortcutAction? {
        let lower = key.lowercased()

        if modifiers.contains(.command) {
            if modifiers.contains(.shift), lower == "e" {
                return .launchExpedition
            }
            switch lower {
            case "r": return .refreshInbox
            case "1": return .selectBucket(.green)
            case "2": return .selectBucket(.amber)
            case "3": return .selectBucket(.saved)
            case "4": return .selectBucket(.applied)
            default: return nil
            }
        }

        // Suppress all single-key and arrow navigation shortcuts when editing text.
        if isTextInputFocused || !modifiers.isEmpty {
            return nil
        }

        switch lower {
        case "j", "downarrow":
            return .nextJob
        case "k", "uparrow":
            return .previousJob
        case "s":
            return .saveJob
        case "a":
            return .markApplied
        case "x":
            return .dismissJob
        case "o":
            return .openPosting
        case "g":
            return .openGapSheet
        default:
            return nil
        }
    }
}
