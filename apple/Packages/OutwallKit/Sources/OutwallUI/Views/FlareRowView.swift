import OutwallAPI
import OutwallCore
import SwiftUI

/// Compact row in the Flare Inbox list displaying verdict, score, company, and salary vs. floor.
public struct FlareRowView: View {
    public let job: JobSummaryResponse
    public let companyName: String
    public let salaryLine: String

    public init(job: JobSummaryResponse, companyName: String, salaryLine: String) {
        self.job = job
        self.companyName = companyName
        self.salaryLine = salaryLine
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(job.title)
                    .font(.headline)
                    .foregroundStyle(OutwallTheme.slateText)
                    .lineLimit(2)

                Spacer(minLength: 4)

                FlareBadgeView(flare: job.flare, score: job.aiScore)
            }

            HStack(spacing: 8) {
                Text(companyName)
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(OutwallTheme.slateText.opacity(0.9))

                Text("•")
                    .foregroundStyle(OutwallTheme.slateMuted)

                Text(job.matchedTerritory ?? job.locationRaw)
                    .font(.subheadline)
                    .foregroundStyle(OutwallTheme.slateMuted)
                    .lineLimit(1)

                if let workplaceBadge = WorkplaceBadge.label(for: job.workplaceType) {
                    Text(workplaceBadge)
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(
                            job.workplaceType == "remote" ? OutwallTheme.emerald : OutwallTheme.amber
                        )
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(
                            (job.workplaceType == "remote" ? OutwallTheme.emerald : OutwallTheme.amber)
                                .opacity(0.14),
                            in: Capsule()
                        )
                }

                if job.requiresLeetcode {
                    LeetCodeBadgeView()
                }
            }

            HStack(spacing: 8) {
                Text(salaryLine)
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(
                        job.salaryStatus == "unlisted" ? OutwallTheme.slateMuted : OutwallTheme.slateText.opacity(0.85)
                    )
                    .lineLimit(1)

                Spacer(minLength: 4)

                SalaryStatusPillView(salaryStatus: job.salaryStatus)

                if job.tailoredResumeCount > 0 {
                    Label("\(job.tailoredResumeCount)", systemImage: "doc.text.fill")
                        .font(.caption2.monospacedDigit())
                        .foregroundStyle(OutwallTheme.emerald)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(OutwallTheme.emerald.opacity(0.12), in: Capsule())
                }
            }
        }
        .padding(.vertical, 6)
    }
}
