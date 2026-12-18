import Foundation
import Observation
import OutwallAPI

/// Editable draft answer for a single Skill Check gap question.
public struct TailorGapAnswerDraft: Identifiable, Sendable, Equatable {
    public let id: String
    public var status: String
    public var userContext: String
    public var saveToDossier: Bool
    public var rememberNonExperience: Bool

    public init(
        id: String,
        status: String = "none",
        userContext: String = "",
        saveToDossier: Bool = false,
        rememberNonExperience: Bool = false
    ) {
        self.id = id
        self.status = status
        self.userContext = userContext
        self.saveToDossier = saveToDossier
        self.rememberNonExperience = rememberNonExperience
    }

    public func toInput() -> TailorGapAnswerInput {
        let trimmed = userContext.trimmingCharacters(in: .whitespacesAndNewlines)
        return TailorGapAnswerInput(
            questionId: id,
            status: status,
            userContext: status == "none" ? nil : (trimmed.isEmpty ? nil : trimmed),
            saveToDossier: status == "confirmed" ? saveToDossier : false,
            rememberNonExperience: status == "none" ? rememberNonExperience : false
        )
    }
}

/// Manages the 3-step Dossier-grounded Resume Tailoring Studio (`Skill Check` -> `Generating` -> `Review & Apply`).
@MainActor
@Observable
public final class TailorResumeViewModel {
    public let jobId: String
    public let jobTitle: String

    public private(set) var sessions: [TailorSessionResponse] = []
    public private(set) var activeSession: TailorSessionResponse?
    public var answerDrafts: [String: TailorGapAnswerDraft] = [:]

    public var headerFullName: String = ""
    public var headerEmail: String = ""
    public var headerPhone: String = ""
    public var headerLocation: String = ""
    public var headerLinkedin: String = ""
    public var headerGithub: String = ""
    public var headerWebsite: String = ""

    public private(set) var pdfData: Data?
    public private(set) var pdfFileURL: URL?
    public private(set) var isLoading: Bool = false
    public private(set) var isGenerating: Bool = false
    public private(set) var isApplying: Bool = false
    public var errorMessage: String?
    public var appliedConfirmation: String?

    public var onJobMarkedApplied: (@MainActor () async -> Void)?
    public var onHeaderChanged: (@MainActor (CandidateHeaderInput) -> Void)?

    private let client: any OutwallAPIClientProtocol

    public init(
        jobId: String,
        jobTitle: String,
        client: any OutwallAPIClientProtocol,
        initialHeader: CandidateHeaderInput? = nil,
        onHeaderChanged: (@MainActor (CandidateHeaderInput) -> Void)? = nil
    ) {
        self.jobId = jobId
        self.jobTitle = jobTitle
        self.client = client
        self.onHeaderChanged = onHeaderChanged
        if let initialHeader {
            self.headerFullName = initialHeader.fullName ?? ""
            self.headerEmail = initialHeader.email ?? ""
            self.headerPhone = initialHeader.phone ?? ""
            self.headerLocation = initialHeader.location ?? ""
            self.headerLinkedin = initialHeader.linkedin ?? ""
            self.headerGithub = initialHeader.github ?? ""
            self.headerWebsite = initialHeader.website ?? ""
        }
    }

    public func loadSessions() async {
        isLoading = true
        errorMessage = nil
        defer { isLoading = false }

        do {
            let list = try await client.listTailorSessions(jobId: jobId)
            self.sessions = list
            if let first = list.first {
                await selectSession(first)
            } else {
                self.activeSession = nil
            }
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    public func startNewSession() async {
        isLoading = true
        errorMessage = nil
        appliedConfirmation = nil
        defer { isLoading = false }

        let header = buildCandidateHeader()
        if let header {
            onHeaderChanged?(header)
        }

        do {
            let created = try await client.createTailorSession(
                jobId: jobId,
                request: TailorSessionCreateRequest(
                    provider: nil,
                    model: nil,
                    candidateHeader: header
                )
            )
            self.sessions.insert(created, at: 0)
            await selectSession(created)
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    public func selectSession(_ session: TailorSessionResponse) async {
        self.activeSession = session
        self.pdfData = nil
        self.pdfFileURL = nil
        self.errorMessage = session.errorMessage

        var drafts: [String: TailorGapAnswerDraft] = [:]
        let existingById = Dictionary(uniqueKeysWithValues: session.gapAnswers.map { ($0.questionId, $0) })
        for q in session.gapQuestions {
            if let existing = existingById[q.id] {
                drafts[q.id] = TailorGapAnswerDraft(
                    id: q.id,
                    status: existing.status,
                    userContext: existing.userContext ?? "",
                    saveToDossier: existing.saveToDossier,
                    rememberNonExperience: existing.rememberNonExperience
                )
            } else {
                drafts[q.id] = TailorGapAnswerDraft(id: q.id)
            }
        }
        self.answerDrafts = drafts

        if session.pdfReady {
            await loadPDF(sessionId: session.id)
        }
    }

    public func answerBinding(for questionId: String) -> TailorGapAnswerDraft {
        answerDrafts[questionId] ?? TailorGapAnswerDraft(id: questionId)
    }

    public func updateAnswer(_ draft: TailorGapAnswerDraft) {
        answerDrafts[draft.id] = draft
    }

    @discardableResult
    public func confirmAndGenerate() async -> Bool {
        guard let session = activeSession else { return false }
        isGenerating = true
        errorMessage = nil
        defer { isGenerating = false }

        let answers = session.gapQuestions.map { q in
            (answerDrafts[q.id] ?? TailorGapAnswerDraft(id: q.id)).toInput()
        }
        let header = buildCandidateHeader()
        if let header {
            onHeaderChanged?(header)
        }

        do {
            let updated = try await client.confirmTailorSession(
                sessionId: session.id,
                request: TailorSessionConfirmRequest(
                    answers: answers,
                    candidateHeader: header
                )
            )
            replaceSession(updated)
            await selectSession(updated)
            return true
        } catch {
            self.errorMessage = error.localizedDescription
            return false
        }
    }

    public func loadPDF(sessionId: String) async {
        do {
            let bytes = try await client.downloadTailorSessionPDF(sessionId: sessionId, download: false)
            self.pdfData = bytes
            let filename = activeSession?.pdfFilename ?? "outwall-resume-\(sessionId).pdf"
            let url = FileManager.default.temporaryDirectory.appendingPathComponent(filename)
            try bytes.write(to: url, options: .atomic)
            self.pdfFileURL = url
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    @discardableResult
    public func markAppliedWithActiveResume() async -> Bool {
        guard let session = activeSession else { return false }
        isApplying = true
        errorMessage = nil
        appliedConfirmation = nil
        defer { isApplying = false }

        do {
            _ = try await client.updateJobStatus(
                id: jobId,
                request: JobStatusUpdateRequest(
                    triageStatus: "applied",
                    notes: nil,
                    appliedTailorSessionId: session.id
                )
            )
            self.appliedConfirmation = "Marked applied with this resume"
            await onJobMarkedApplied?()
            return true
        } catch {
            self.errorMessage = error.localizedDescription
            return false
        }
    }

    private func replaceSession(_ updated: TailorSessionResponse) {
        if let idx = sessions.firstIndex(where: { $0.id == updated.id }) {
            sessions[idx] = updated
        } else {
            sessions.insert(updated, at: 0)
        }
    }

    private func buildCandidateHeader() -> CandidateHeaderInput? {
        let name = headerFullName.trimmingCharacters(in: .whitespacesAndNewlines)
        let email = headerEmail.trimmingCharacters(in: .whitespacesAndNewlines)
        let phone = headerPhone.trimmingCharacters(in: .whitespacesAndNewlines)
        let location = headerLocation.trimmingCharacters(in: .whitespacesAndNewlines)
        let linkedin = headerLinkedin.trimmingCharacters(in: .whitespacesAndNewlines)
        let github = headerGithub.trimmingCharacters(in: .whitespacesAndNewlines)
        let website = headerWebsite.trimmingCharacters(in: .whitespacesAndNewlines)

        if name.isEmpty && email.isEmpty && phone.isEmpty && location.isEmpty
            && linkedin.isEmpty && github.isEmpty && website.isEmpty
        {
            return nil
        }
        return CandidateHeaderInput(
            fullName: name.isEmpty ? nil : name,
            email: email.isEmpty ? nil : email,
            phone: phone.isEmpty ? nil : phone,
            location: location.isEmpty ? nil : location,
            linkedin: linkedin.isEmpty ? nil : linkedin,
            github: github.isEmpty ? nil : github,
            website: website.isEmpty ? nil : website
        )
    }
}
