import OutwallAPI
import OutwallCore
import SwiftUI

/// 3-step Dossier-grounded Resume Tailoring Studio (`Skill Check` -> `Generating` -> `Review & Apply`).
public struct TailorResumeSheet: View {
    @Bindable public var viewModel: TailorResumeViewModel
    @Environment(\.dismiss) private var dismiss

    public init(viewModel: TailorResumeViewModel) {
        self.viewModel = viewModel
    }

    public var body: some View {
        NavigationStack {
            Group {
                if viewModel.isLoading && viewModel.activeSession == nil {
                    ProgressView("Loading Tailor Studio…")
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 16) {
                            headerControls
                            if let error = viewModel.errorMessage {
                                errorBanner(error)
                            }
                            if let applied = viewModel.appliedConfirmation {
                                Label(applied, systemImage: "checkmark.seal.fill")
                                    .foregroundStyle(OutwallTheme.emerald)
                                    .font(.subheadline.weight(.semibold))
                            }

                            if let session = viewModel.activeSession {
                                stepBody(for: session)
                            } else {
                                emptySessionCard
                            }
                        }
                        .padding(16)
                    }
                    .background(OutwallTheme.background)
                }
            }
            .navigationTitle("Resume Tailoring Studio")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                }
                ToolbarItem(placement: .primaryAction) {
                    Button {
                        Task { await viewModel.startNewSession() }
                    } label: {
                        Label("New Run", systemImage: "plus")
                    }
                    .disabled(viewModel.isLoading || viewModel.isGenerating)
                }
            }
            .task {
                await viewModel.loadSessions()
            }
        }
        #if os(macOS)
        .frame(minWidth: 720, minHeight: 620)
        #endif
    }

    private var headerControls: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(viewModel.jobTitle)
                .font(.headline)
                .foregroundStyle(OutwallTheme.slateText)

            if !viewModel.sessions.isEmpty {
                Picker("Session", selection: Binding(
                    get: { viewModel.activeSession?.id ?? "" },
                    set: { newId in
                        if let match = viewModel.sessions.first(where: { $0.id == newId }) {
                            Task { await viewModel.selectSession(match) }
                        }
                    }
                )) {
                    ForEach(viewModel.sessions) { session in
                        Text("\(session.status.replacingOccurrences(of: "_", with: " ").capitalized) · \(session.createdAt.formatted(date: .abbreviated, time: .shortened))")
                            .tag(session.id)
                    }
                }
                .pickerStyle(.menu)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(OutwallTheme.surface, in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(OutwallTheme.border, lineWidth: 1))
    }

    private var emptySessionCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Start a Dossier-Grounded Resume Run")
                .font(.headline)
                .foregroundStyle(OutwallTheme.slateText)
            Text("Outwall analyzes the job description against your verified Dossier, asks up to 5 concise gap questions, honors non-experience guardrails, and compiles a 1-page Typst PDF.")
                .font(.subheadline)
                .foregroundStyle(OutwallTheme.slateMuted)

            resumeHeaderDisclosure

            Button {
                Task { await viewModel.startNewSession() }
            } label: {
                Label("Start Skill Check", systemImage: "wand.and.stars")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .tint(OutwallTheme.emerald)
            .disabled(viewModel.isLoading)
        }
        .padding(16)
        .background(OutwallTheme.surface, in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(OutwallTheme.border, lineWidth: 1))
    }

    @ViewBuilder
    private func stepBody(for session: TailorSessionResponse) -> some View {
        if viewModel.isGenerating || session.status == "generating" {
            VStack(spacing: 12) {
                ProgressView()
                Text("Generating Dossier-grounded resume & compiling 1-page PDF…")
                    .font(.subheadline)
                    .foregroundStyle(OutwallTheme.slateMuted)
            }
            .frame(maxWidth: .infinity)
            .padding(28)
            .background(OutwallTheme.surface, in: RoundedRectangle(cornerRadius: 12))
        } else if session.status == "awaiting_gap_answers" {
            skillCheckView(session)
        } else if session.status == "completed" {
            reviewAndApplyView(session)
        } else {
            failedSessionView(session)
        }
    }

    private func failedSessionView(_ session: TailorSessionResponse) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Resume Generation Failed", systemImage: "xmark.octagon.fill")
                .font(.headline)
                .foregroundStyle(OutwallTheme.crimson)
            if let message = session.errorMessage, !message.isEmpty {
                Text(message)
                    .font(.subheadline)
                    .foregroundStyle(OutwallTheme.slateMuted)
            } else {
                Text("This tailoring run ended with status '\(session.status)'.")
                    .font(.subheadline)
                    .foregroundStyle(OutwallTheme.slateMuted)
            }
            Button {
                Task { await viewModel.startNewSession() }
            } label: {
                Label("Start New Run", systemImage: "arrow.clockwise")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .tint(OutwallTheme.emerald)
            .disabled(viewModel.isLoading)
        }
        .padding(16)
        .background(OutwallTheme.surface, in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(OutwallTheme.border, lineWidth: 1))
    }

    private func skillCheckView(_ session: TailorSessionResponse) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Step 1: Skill Check (\(session.gapQuestions.count) Questions)")
                .font(.headline)
                .foregroundStyle(OutwallTheme.slateText)

            if session.gapQuestions.isEmpty {
                Text("No major skill gaps detected. Ready to generate directly from your Dossier.")
                    .font(.subheadline)
                    .foregroundStyle(OutwallTheme.emerald)
            } else {
                ForEach(session.gapQuestions) { question in
                    let draft = viewModel.answerBinding(for: question.id)
                    VStack(alignment: .leading, spacing: 8) {
                        HStack {
                            Text(question.skill)
                                .font(.subheadline.weight(.bold))
                                .foregroundStyle(OutwallTheme.slateText)
                            Spacer()
                            Text(question.importance.uppercased())
                                .font(.caption2.weight(.bold))
                                .foregroundStyle(OutwallTheme.amber)
                        }
                        Text(question.question)
                            .font(.subheadline)
                            .foregroundStyle(OutwallTheme.slateText)
                        Text(question.jdContext)
                            .font(.caption)
                            .foregroundStyle(OutwallTheme.slateMuted)

                        Picker("Experience", selection: Binding(
                            get: { draft.status },
                            set: { newVal in
                                var copy = draft
                                copy.status = newVal
                                viewModel.updateAnswer(copy)
                            }
                        )) {
                            Text("Have It").tag("confirmed")
                            Text("Adjacent").tag("adjacent")
                            Text("None").tag("none")
                        }
                        .pickerStyle(.segmented)

                        if draft.status == "confirmed" {
                            TextField("Grounded context or metrics from your work", text: Binding(
                                get: { draft.userContext },
                                set: { newVal in
                                    var copy = draft
                                    copy.userContext = newVal
                                    viewModel.updateAnswer(copy)
                                }
                            ))
                            .textFieldStyle(.roundedBorder)

                            Toggle("Save to verified Dossier", isOn: Binding(
                                get: { draft.saveToDossier },
                                set: { newVal in
                                    var copy = draft
                                    copy.saveToDossier = newVal
                                    viewModel.updateAnswer(copy)
                                }
                            ))
                            .font(.caption)
                        } else if draft.status == "adjacent" {
                            TextField("Optional bridge note for interview prep only (never put on PDF)", text: Binding(
                                get: { draft.userContext },
                                set: { newVal in
                                    var copy = draft
                                    copy.userContext = newVal
                                    viewModel.updateAnswer(copy)
                                }
                            ))
                            .textFieldStyle(.roundedBorder)
                        } else {
                            Toggle("Remember guardrail (do not claim)", isOn: Binding(
                                get: { draft.rememberNonExperience },
                                set: { newVal in
                                    var copy = draft
                                    copy.rememberNonExperience = newVal
                                    viewModel.updateAnswer(copy)
                                }
                            ))
                            .font(.caption)
                        }
                    }
                    .padding(12)
                    .background(OutwallTheme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10))
                }
            }

            resumeHeaderDisclosure

            Button {
                Task { _ = await viewModel.confirmAndGenerate() }
            } label: {
                Text("Confirm & Generate Resume")
                    .font(.subheadline.weight(.semibold))
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .tint(OutwallTheme.emerald)
            .disabled(viewModel.isGenerating)
        }
        .padding(14)
        .background(OutwallTheme.surface, in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(OutwallTheme.border, lineWidth: 1))
    }

    private func reviewAndApplyView(_ session: TailorSessionResponse) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("Step 3: Review & Apply")
                    .font(.headline)
                    .foregroundStyle(OutwallTheme.slateText)
                Spacer()
                if let pages = session.pageCount {
                    Text("\(pages) page")
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(OutwallTheme.emerald)
                }
            }

            if let pdfData = viewModel.pdfData {
                PDFPreviewView(data: pdfData)
                    .frame(minHeight: 420)
                    .clipShape(RoundedRectangle(cornerRadius: 10))
                    .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(OutwallTheme.border, lineWidth: 1))
            }

            HStack(spacing: 10) {
                if let fileURL = viewModel.pdfFileURL {
                    ShareLink(item: fileURL) {
                        Label("Export PDF", systemImage: "square.and.arrow.up")
                            .lineLimit(1)
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.bordered)
                }

                Button {
                    Task { _ = await viewModel.markAppliedWithActiveResume() }
                } label: {
                    Label(
                        viewModel.isApplying ? "Applying…" : "Mark Applied",
                        systemImage: "checkmark.seal.fill"
                    )
                    .lineLimit(1)
                    .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .tint(OutwallTheme.emerald)
                .disabled(viewModel.isApplying)
            }

            if let content = session.tailoredContent {
                VStack(alignment: .leading, spacing: 8) {
                    Text("Tailored Summary")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(OutwallTheme.emerald)
                    Text(content.summary)
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.slateText)
                        .textSelection(.enabled)
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(OutwallTheme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10))
            }

            if let prep = session.interviewPrep {
                VStack(alignment: .leading, spacing: 8) {
                    Text("Interview Prep Talking Points")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(OutwallTheme.amber)
                    if !prep.matchedKeywords.isEmpty {
                        Text("Keywords: \(prep.matchedKeywords.joined(separator: ", "))")
                            .font(.caption)
                            .foregroundStyle(OutwallTheme.slateMuted)
                    }
                    ForEach(prep.gapTalkingPoints, id: \.skill) { point in
                        VStack(alignment: .leading, spacing: 2) {
                            Text("\(point.skill) (\(point.disposition))")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(OutwallTheme.slateText)
                            Text(point.talkingPoint)
                                .font(.caption)
                                .foregroundStyle(OutwallTheme.slateMuted)
                        }
                    }
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(OutwallTheme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10))
            }
        }
        .padding(14)
        .background(OutwallTheme.surface, in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(OutwallTheme.border, lineWidth: 1))
    }

    private var resumeHeaderDisclosure: some View {
        let missingName = viewModel.headerFullName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        return DisclosureGroup(
            missingName
                ? "Resume Contact Header (Add Name/Email to replace 'Local Scout')"
                : "Resume Contact Header (\(viewModel.headerFullName))"
        ) {
            VStack(spacing: 8) {
                TextField("Full Name", text: $viewModel.headerFullName)
                TextField("Email", text: $viewModel.headerEmail)
                    #if os(iOS)
                    .keyboardType(.emailAddress)
                    .textInputAutocapitalization(.never)
                    #endif
                TextField("Phone", text: $viewModel.headerPhone)
                    #if os(iOS)
                    .keyboardType(.phonePad)
                    #endif
                TextField("Location (e.g. Toronto, ON)", text: $viewModel.headerLocation)
                TextField("LinkedIn URL", text: $viewModel.headerLinkedin)
                    #if os(iOS)
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    #endif
                TextField("GitHub URL", text: $viewModel.headerGithub)
                    #if os(iOS)
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    #endif
                TextField("Website URL", text: $viewModel.headerWebsite)
                    #if os(iOS)
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    #endif
                Text("Saved locally on this device for PDF generation; never sent in LLM prompts.")
                    .font(.caption2)
                    .foregroundStyle(OutwallTheme.slateMuted)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .textFieldStyle(.roundedBorder)
            .autocorrectionDisabled()
            .padding(.top, 6)
        }
    }

    private func errorBanner(_ message: String) -> some View {
        Label(message, systemImage: "exclamationmark.triangle.fill")
            .font(.caption)
            .foregroundStyle(OutwallTheme.crimson)
            .padding(10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(OutwallTheme.crimson.opacity(0.14), in: RoundedRectangle(cornerRadius: 8))
    }
}
