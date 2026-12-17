import Foundation
import Observation
import OutwallAPI

/// Manages full JD, Stage-3 gap analysis, and editable notes for a selected job.
@MainActor
@Observable
public final class JobDetailViewModel {
    public private(set) var detail: JobDetailResponse?
    public var notesDraft: String = ""
    public private(set) var isLoading: Bool = false
    public private(set) var isSavingNotes: Bool = false
    public var errorMessage: String?
    public var saveConfirmation: String?

    private let client: any OutwallAPIClientProtocol

    public init(client: any OutwallAPIClientProtocol) {
        self.client = client
    }

    public var hasUnsavedNotes: Bool {
        guard let detail else { return false }
        return notesDraft != (detail.notes ?? "")
    }

    /// Load complete job detail (`GET /api/v1/jobs/{id}`).
    public func loadJob(id: String?) async {
        guard let id, !id.isEmpty else {
            detail = nil
            notesDraft = ""
            errorMessage = nil
            return
        }
        isLoading = true
        errorMessage = nil
        saveConfirmation = nil
        defer { isLoading = false }

        do {
            let fetched = try await client.getJob(id: id)
            self.detail = fetched
            self.notesDraft = fetched.notes ?? ""
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    /// Persist edited notes via `PATCH /api/v1/jobs/{id}/status` without altering `triage_status`.
    @discardableResult
    public func saveNotes() async -> Bool {
        guard let jobId = detail?.id else { return false }
        isSavingNotes = true
        errorMessage = nil
        saveConfirmation = nil
        defer { isSavingNotes = false }

        do {
            let updated = try await client.updateJobStatus(
                id: jobId,
                request: JobStatusUpdateRequest(
                    triageStatus: nil,
                    notes: notesDraft,
                    appliedTailorSessionId: nil
                )
            )
            self.detail = updated
            self.notesDraft = updated.notes ?? ""
            self.saveConfirmation = "Notes saved"
            return true
        } catch {
            self.errorMessage = error.localizedDescription
            return false
        }
    }
}
