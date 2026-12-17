import Foundation
import OutwallAPI

/// Formats job salary ranges and regional floor comparisons while explicitly preserving `unlisted`.
public enum SalaryFormatter {
    /// Format a compact salary summary for list rows and notifications.
    public static func summary(
        salaryMin: Int?,
        salaryMax: Int?,
        salaryCurrency: String?,
        salaryRaw: String?,
        salaryStatus: String,
        floorAmount: Int? = nil,
        floorCurrency: String? = nil
    ) -> String {
        let baseText: String
        if let min = salaryMin, let max = salaryMax {
            let curr = (salaryCurrency ?? "USD").uppercased()
            if min == max {
                baseText = "\(curr) \(formatNumber(min))"
            } else {
                baseText = "\(curr) \(formatNumber(min)) - \(formatNumber(max))"
            }
        } else if let max = salaryMax {
            let curr = (salaryCurrency ?? "USD").uppercased()
            baseText = "Up to \(curr) \(formatNumber(max))"
        } else if let min = salaryMin {
            let curr = (salaryCurrency ?? "USD").uppercased()
            baseText = "From \(curr) \(formatNumber(min))"
        } else if let raw = salaryRaw?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty {
            baseText = raw
        } else {
            baseText = "Salary unlisted"
        }

        let effectiveText = (salaryStatus == "unlisted" && salaryMin == nil && salaryMax == nil && (salaryRaw?.isEmpty ?? true))
            ? "Salary unlisted"
            : baseText

        if let floorAmount {
            let curr = (floorCurrency ?? salaryCurrency ?? "USD").uppercased()
            return "\(effectiveText) · Floor \(curr) \(formatNumber(floorAmount))"
        }
        return effectiveText
    }

    public static func summary(for job: JobSummaryResponse, floorAmount: Int? = nil, floorCurrency: String? = nil) -> String {
        summary(
            salaryMin: job.salaryMin,
            salaryMax: job.salaryMax,
            salaryCurrency: job.salaryCurrency,
            salaryRaw: job.salaryRaw,
            salaryStatus: job.salaryStatus,
            floorAmount: floorAmount,
            floorCurrency: floorCurrency
        )
    }

    public static func summary(for job: JobDetailResponse) -> String {
        summary(
            salaryMin: job.salaryMin,
            salaryMax: job.salaryMax,
            salaryCurrency: job.salaryCurrency,
            salaryRaw: job.salaryRaw,
            salaryStatus: job.salaryStatus,
            floorAmount: job.minBaseFloor,
            floorCurrency: job.floorCurrency
        )
    }

    public static func statusLabel(for status: String) -> String {
        switch status {
        case "meets_floor":
            return "Meets Floor"
        case "straddles_floor":
            return "Straddles Floor"
        case "below_floor":
            return "Below Floor"
        default:
            return "Salary unlisted"
        }
    }

    private static func formatNumber(_ value: Int) -> String {
        let formatter = NumberFormatter()
        formatter.numberStyle = .decimal
        formatter.usesGroupingSeparator = true
        formatter.groupingSeparator = ","
        formatter.locale = Locale(identifier: "en_US")
        return formatter.string(from: NSNumber(value: value)) ?? String(value)
    }
}
