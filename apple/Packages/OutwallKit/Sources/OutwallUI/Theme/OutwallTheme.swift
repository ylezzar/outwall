import SwiftUI

/// Dark-first Slate Scout Regiment design tokens and shared semantic badges.
public enum OutwallTheme {
    public static let background = Color(red: 0x09 / 255.0, green: 0x0D / 255.0, blue: 0x16 / 255.0)
    public static let surface = Color(red: 0x0F / 255.0, green: 0x17 / 255.0, blue: 0x2A / 255.0)
    public static let surfaceElevated = Color(red: 0x16 / 255.0, green: 0x20 / 255.0, blue: 0x38 / 255.0)
    public static let border = Color(red: 0x1E / 255.0, green: 0x29 / 255.0, blue: 0x3B / 255.0)

    public static let emerald = Color(red: 0x10 / 255.0, green: 0xB9 / 255.0, blue: 0x81 / 255.0)
    public static let amber = Color(red: 0xF5 / 255.0, green: 0x9E / 255.0, blue: 0x0B / 255.0)
    public static let crimson = Color(red: 0xEF / 255.0, green: 0x44 / 255.0, blue: 0x44 / 255.0)
    public static let violet = Color(red: 0xA7 / 255.0, green: 0x8B / 255.0, blue: 0xFA / 255.0)
    public static let slateText = Color(red: 0xF8 / 255.0, green: 0xFA / 255.0, blue: 0xFC / 255.0)
    public static let slateMuted = Color(red: 0x94 / 255.0, green: 0xA3 / 255.0, blue: 0xB8 / 255.0)

    public static func flareColor(for flare: String?) -> Color {
        switch flare?.lowercased() {
        case "green":
            return emerald
        case "amber":
            return amber
        case "red":
            return crimson
        default:
            return slateMuted
        }
    }

    public static func flareLabel(for flare: String?) -> String {
        switch flare?.lowercased() {
        case "green":
            return "Green Flare"
        case "amber":
            return "Amber Flare"
        case "red":
            return "Red Flare"
        default:
            return "Pending"
        }
    }
}

/// Minimalist geometric wing emblem representing Outwall's Scout Regiment motif.
public struct WingMarkShape: Shape {
    public init() {}

    public func path(in rect: CGRect) -> Path {
        var path = Path()
        let w = rect.width
        let h = rect.height
        path.move(to: CGPoint(x: w * 0.12, y: h * 0.80))
        path.addLine(to: CGPoint(x: w * 0.45, y: h * 0.14))
        path.addLine(to: CGPoint(x: w * 0.88, y: h * 0.34))
        path.addLine(to: CGPoint(x: w * 0.56, y: h * 0.48))
        path.addLine(to: CGPoint(x: w * 0.78, y: h * 0.68))
        path.addLine(to: CGPoint(x: w * 0.38, y: h * 0.66))
        path.closeSubpath()
        return path
    }
}

/// Geometric brand badge.
public struct WingMarkView: View {
    public var size: CGFloat

    public init(size: CGFloat = 18) {
        self.size = size
    }

    public var body: some View {
        WingMarkShape()
            .fill(OutwallTheme.emerald)
            .frame(width: size, height: size)
            .accessibilityHidden(true)
    }
}

/// Semantic Flare badge with accessible label and tabular score readout.
public struct FlareBadgeView: View {
    public let flare: String?
    public let score: Int?

    public init(flare: String?, score: Int?) {
        self.flare = flare
        self.score = score
    }

    public var body: some View {
        let color = OutwallTheme.flareColor(for: flare)
        HStack(spacing: 6) {
            Circle()
                .fill(color)
                .frame(width: 7, height: 7)
            Text(OutwallTheme.flareLabel(for: flare))
                .font(.caption.weight(.semibold))
            if let score {
                Text("\(score)")
                    .font(.caption.monospacedDigit().weight(.bold))
            }
        }
        .foregroundStyle(color)
        .padding(.horizontal, 8)
        .padding(.vertical, 3)
        .background(color.opacity(0.14), in: Capsule())
        .overlay(Capsule().strokeBorder(color.opacity(0.35), lineWidth: 1))
    }
}

/// Semantic salary status pill explicitly highlighting `unlisted` salaries.
public struct SalaryStatusPillView: View {
    public let salaryStatus: String

    public init(salaryStatus: String) {
        self.salaryStatus = salaryStatus
    }

    public var body: some View {
        let color: Color = switch salaryStatus {
        case "meets_floor": OutwallTheme.emerald
        case "straddles_floor": OutwallTheme.amber
        case "below_floor": OutwallTheme.crimson
        default: OutwallTheme.slateMuted
        }
        Text(SalaryStatusLabel(salaryStatus))
            .font(.caption2.weight(.medium))
            .foregroundStyle(color)
            .padding(.horizontal, 7)
            .padding(.vertical, 2)
            .background(color.opacity(0.12), in: Capsule())
    }

    private func SalaryStatusLabel(_ status: String) -> String {
        switch status {
        case "meets_floor": return "Meets Floor"
        case "straddles_floor": return "Straddles Floor"
        case "below_floor": return "Below Floor"
        default: return "Salary unlisted"
        }
    }
}

/// Violet pill indicating a company requires LeetCode-style DSA interviews.
public struct LeetCodeBadgeView: View {
    public init() {}

    public var body: some View {
        Text("LeetCode")
            .font(.caption2.weight(.semibold))
            .foregroundStyle(OutwallTheme.violet)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(OutwallTheme.violet.opacity(0.14), in: Capsule())
            .overlay(Capsule().strokeBorder(OutwallTheme.violet.opacity(0.35), lineWidth: 1))
    }
}
