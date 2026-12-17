import OutwallAPI
import OutwallCore
import SwiftUI

/// Split-pane inspector showing salary vs. floor, Stage-3 evaluation, editable notes, and full JD.
public struct JobDetailView: View {
    @Bindable public var detailVM: JobDetailViewModel
    @Bindable public var inbox: FlareInboxViewModel
    public var isTextInputFocused: FocusState<Bool>.Binding
    public let onOpenGapSheet: () -> Void

    @Environment(\.openURL) private var openURL

    public init(
        detailVM: JobDetailViewModel,
        inbox: FlareInboxViewModel,
        isTextInputFocused: FocusState<Bool>.Binding,
        onOpenGapSheet: @escaping () -> Void
    ) {
        self.detailVM = detailVM
        self.inbox = inbox
        self.isTextInputFocused = isTextInputFocused
        self.onOpenGapSheet = onOpenGapSheet
    }

    public var body: some View {
        Group {
            if detailVM.isLoading && detailVM.detail == nil {
                ProgressView("Loading Job Details…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let job = detailVM.detail {
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        headerSection(job)
                        triageActionRow(job)
                        salaryFloorSection(job)
                        stageThreeGapSection(job)
                        notesSection(job)
                        descriptionSection(job)
                    }
                    .padding(20)
                }
                .background(OutwallTheme.background)
            } else if let error = detailVM.errorMessage {
                ContentUnavailableView(
                    "Unable to Load Role",
                    systemImage: "exclamationmark.triangle",
                    description: Text(error)
                )
            } else {
                ContentUnavailableView(
                    "Select a Flare",
                    systemImage: "flame",
                    description: Text("Choose a role from the inbox to inspect its salary parity, fit evaluation, and job description.")
                )
            }
        }
        .toolbar {
            if let job = detailVM.detail {
                ToolbarItemGroup(placement: .automatic) {
                    Button {
                        onOpenGapSheet()
                    } label: {
                        Label("JD + Gap Sheet", systemImage: "doc.text.magnifyingglass")
                    }
                    if let postingURL = URL(string: job.url) {
                        Button {
                            openURL(postingURL)
                        } label: {
                            Label("Open Posting", systemImage: "arrow.up.right.square")
                        }
                    }
                }
            }
        }
    }

    private func headerSection(_ job: JobDetailResponse) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top, spacing: 12) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(job.title)
                        .font(.title2.weight(.bold))
                        .foregroundStyle(OutwallTheme.slateText)
                    Text("\(job.companyId.capitalized) • \(job.matchedTerritory ?? job.locationRaw)")
                        .font(.subheadline)
                        .foregroundStyle(OutwallTheme.slateMuted)
                }
                Spacer()
                FlareBadgeView(flare: job.flare, score: job.aiScore)
            }

            HStack(spacing: 12) {
                if let odds = job.landingOdds {
                    Label("Landing Odds: \(odds)", systemImage: "gauge.medium")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(OutwallTheme.slateMuted)
                }
                if let archetype = job.bestArchetype {
                    Label(archetype, systemImage: "person.text.rectangle")
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.slateMuted)
                }
                if job.tailoredResumeCount > 0 {
                    Label("\(job.tailoredResumeCount) tailored", systemImage: "doc.text.fill")
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(OutwallTheme.emerald)
                }
            }
        }
    }

    private func triageActionRow(_ job: JobDetailResponse) -> some View {
        HStack(spacing: 10) {
            Button {
                Task { await inbox.applyTriage(jobId: job.id, status: "saved") }
            } label: {
                Label("Save", systemImage: "bookmark.fill")
            }
            .buttonStyle(.borderedProminent)
            .tint(OutwallTheme.emerald)

            Button {
                Task { await inbox.applyTriage(jobId: job.id, status: "applied") }
            } label: {
                Label("Mark Applied", systemImage: "checkmark.seal.fill")
            }
            .buttonStyle(.bordered)

            Button(role: .destructive) {
                Task { await inbox.applyTriage(jobId: job.id, status: "dismissed") }
            } label: {
                Label("Dismiss", systemImage: "xmark")
            }
            .buttonStyle(.bordered)

            Spacer()

            Button("JD + Gap Sheet") {
                onOpenGapSheet()
            }
            .buttonStyle(.bordered)
        }
    }

    private func salaryFloorSection(_ job: JobDetailResponse) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("Compensation & Territory Floor")
                    .font(.headline)
                    .foregroundStyle(OutwallTheme.slateText)
                Spacer()
                SalaryStatusPillView(salaryStatus: job.salaryStatus)
            }

            Text(SalaryFormatter.summary(for: job))
                .font(.body.monospacedDigit().weight(.semibold))
                .foregroundStyle(OutwallTheme.slateText)

            if let reason = job.filterReason, !reason.isEmpty {
                Text(reason)
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.slateMuted)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(OutwallTheme.surface, in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(OutwallTheme.border, lineWidth: 1))
    }

    private func stageThreeGapSection(_ job: JobDetailResponse) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Stage-3 Fit & Gap Analysis")
                .font(.headline)
                .foregroundStyle(OutwallTheme.slateText)

            analysisField(title: "Why Fit", text: job.whyFit ?? "Not evaluated yet.", tint: OutwallTheme.emerald)
            analysisField(title: "Main Gap", text: job.mainGap ?? "No major gap identified.", tint: OutwallTheme.amber)
            if let angle = job.resumeAngle, !angle.isEmpty {
                analysisField(title: "Tailor Angle", text: angle, tint: OutwallTheme.slateText)
            }
            if !job.dealbreakers.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Dealbreakers")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(OutwallTheme.crimson)
                    ForEach(job.dealbreakers, id: \.self) { item in
                        Text("• \(item)")
                            .font(.subheadline)
                            .foregroundStyle(OutwallTheme.crimson)
                    }
                }
            }
            if !job.matchedKeywords.isEmpty {
                Text("Matched Keywords: \(job.matchedKeywords.joined(separator: ", "))")
                    .font(.caption)
                    .foregroundStyle(OutwallTheme.slateMuted)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(OutwallTheme.surface, in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(OutwallTheme.border, lineWidth: 1))
    }

    private func analysisField(title: String, text: String, tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(.caption.weight(.semibold))
                .foregroundStyle(tint)
            Text(text)
                .font(.subheadline)
                .foregroundStyle(OutwallTheme.slateText)
                .textSelection(.enabled)
        }
    }

    private func notesSection(_ job: JobDetailResponse) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("Scout Notes")
                    .font(.headline)
                    .foregroundStyle(OutwallTheme.slateText)
                Spacer()
                if let confirmation = detailVM.saveConfirmation {
                    Text(confirmation)
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.emerald)
                }
                Button(detailVM.isSavingNotes ? "Saving…" : "Save Notes") {
                    Task { await detailVM.saveNotes() }
                }
                .buttonStyle(.borderedProminent)
                .tint(OutwallTheme.emerald)
                .controlSize(.small)
                .disabled(detailVM.isSavingNotes || !detailVM.hasUnsavedNotes)
            }

            TextEditor(text: $detailVM.notesDraft)
                .focused(isTextInputFocused)
                .font(.body)
                .frame(minHeight: 88)
                .padding(8)
                .scrollContentBackground(.hidden)
                .background(OutwallTheme.surfaceElevated, in: RoundedRectangle(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(OutwallTheme.border, lineWidth: 1))
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(OutwallTheme.surface, in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(OutwallTheme.border, lineWidth: 1))
    }

    private func descriptionSection(_ job: JobDetailResponse) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Job Description")
                .font(.headline)
                .foregroundStyle(OutwallTheme.slateText)

            Text(job.descriptionText ?? "No job description available.")
                .font(.callout)
                .foregroundStyle(OutwallTheme.slateText.opacity(0.92))
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(OutwallTheme.surface, in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(OutwallTheme.border, lineWidth: 1))
    }
}
