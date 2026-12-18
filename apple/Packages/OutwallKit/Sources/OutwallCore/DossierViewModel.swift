import Foundation
import Observation
import OutwallAPI

/// Manages Candidate Dossier editing, 404 onboarding, Quick-Add, and YAML import.
@MainActor
@Observable
public final class DossierViewModel {
    public private(set) var dossier: DossierResponse?
    public private(set) var needsOnboarding: Bool = false
    public private(set) var isLoading: Bool = false
    public private(set) var isSaving: Bool = false

    public var headline: String = ""
    public var summary: String = ""
    public var workAuthorization: WorkAuthorization = WorkAuthorization()
    public var roleArchetypes: [RoleArchetype] = []
    public var skills: [SkillCategory] = []
    public var verifiedSkillsText: String = ""
    public var experienceHighlights: [ExperienceHighlight] = []
    public var education: [EducationEntry] = []
    public var publications: [String] = []
    public var verifiedFacts: [VerifiedFact] = []
    public var nonExperienceGuardrails: [NonExperienceGuardrail] = []

    public var yamlDraft: String = ""
    public var errorMessage: String?
    public var saveConfirmation: String?

    private let client: any OutwallAPIClientProtocol

    public init(client: any OutwallAPIClientProtocol) {
        self.client = client
    }

    public func loadDossier() async {
        isLoading = true
        errorMessage = nil
        saveConfirmation = nil
        defer { isLoading = false }

        do {
            let loaded = try await client.getDossier()
            apply(loaded)
        } catch let error as OutwallAPIError {
            if case .httpError(let statusCode, _) = error, statusCode == 404 {
                self.dossier = nil
                self.needsOnboarding = true
            } else {
                self.errorMessage = error.localizedDescription
            }
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    @discardableResult
    public func saveDossier() async -> Bool {
        isSaving = true
        errorMessage = nil
        saveConfirmation = nil
        defer { isSaving = false }

        let verifiedSkills = verifiedSkillsText
            .split(separator: ",")
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }

        let trimmedHeadline = headline.trimmingCharacters(in: .whitespacesAndNewlines)
        let trimmedSummary = summary.trimmingCharacters(in: .whitespacesAndNewlines)

        let request = DossierUpsertRequest(
            headline: trimmedHeadline.isEmpty ? nil : trimmedHeadline,
            summary: trimmedSummary.isEmpty ? nil : trimmedSummary,
            workAuthorization: workAuthorization,
            roleArchetypes: roleArchetypes,
            skills: skills,
            verifiedSkills: verifiedSkills,
            experienceHighlights: experienceHighlights,
            verifiedFacts: verifiedFacts,
            education: education,
            publications: publications,
            nonExperienceGuardrails: nonExperienceGuardrails
        )

        do {
            let saved = try await client.putDossier(request)
            apply(saved)
            self.saveConfirmation = "Dossier saved"
            return true
        } catch {
            self.errorMessage = error.localizedDescription
            return false
        }
    }

    @discardableResult
    public func quickAppend(
        skillCategory: String = "Additional",
        skill: String? = nil,
        factStatement: String? = nil,
        guardrailSkill: String? = nil,
        guardrailReason: String? = nil
    ) async -> Bool {
        var newSkills: [SkillCategory] = []
        if let skill, !skill.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            let cat = skillCategory.trimmingCharacters(in: .whitespacesAndNewlines)
            newSkills.append(SkillCategory(
                category: cat.isEmpty ? "Additional" : cat,
                items: [skill.trimmingCharacters(in: .whitespacesAndNewlines)]
            ))
        }
        var newFacts: [VerifiedFact] = []
        if let factStatement, !factStatement.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            newFacts.append(VerifiedFact(
                id: UUID().uuidString,
                category: "general",
                statement: factStatement.trimmingCharacters(in: .whitespacesAndNewlines),
                tags: [],
                source: "manual",
                createdAt: Date()
            ))
        }
        var newGuardrails: [NonExperienceGuardrail] = []
        if let guardrailSkill, !guardrailSkill.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            let reasonText = guardrailReason?.trimmingCharacters(in: .whitespacesAndNewlines)
            newGuardrails.append(NonExperienceGuardrail(
                skill: guardrailSkill.trimmingCharacters(in: .whitespacesAndNewlines),
                keywords: [],
                reason: (reasonText?.isEmpty == false) ? reasonText : "Do not claim direct experience.",
                requireMandatoryContext: true,
                doNotClaim: true,
                doNotAskAgain: true,
                addedAt: Date()
            ))
        }

        guard !newSkills.isEmpty || !newFacts.isEmpty || !newGuardrails.isEmpty else {
            errorMessage = "Enter at least one skill, verified fact, or guardrail."
            return false
        }

        isSaving = true
        errorMessage = nil
        saveConfirmation = nil
        defer { isSaving = false }

        do {
            let updated = try await client.patchDossier(DossierAppendRequest(
                skills: newSkills,
                nonExperienceGuardrails: newGuardrails,
                verifiedFacts: newFacts,
                experienceHighlights: []
            ))
            apply(updated)
            self.saveConfirmation = "Dossier updated"
            return true
        } catch {
            self.errorMessage = error.localizedDescription
            return false
        }
    }

    @discardableResult
    public func importYAML() async -> Bool {
        let trimmed = yamlDraft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            errorMessage = "YAML content cannot be empty."
            return false
        }

        isSaving = true
        errorMessage = nil
        saveConfirmation = nil
        defer { isSaving = false }

        do {
            let imported = try await client.importDossierYAML(yamlDraft)
            apply(imported)
            self.yamlDraft = ""
            self.saveConfirmation = "Imported Dossier YAML"
            return true
        } catch {
            // Preserve yamlDraft on 422 validation or parse errors.
            self.errorMessage = error.localizedDescription
            return false
        }
    }

    private func apply(_ response: DossierResponse) {
        self.dossier = response
        self.needsOnboarding = false
        self.headline = response.headline ?? ""
        self.summary = response.summary ?? ""
        self.workAuthorization = response.workAuthorization
        self.roleArchetypes = response.roleArchetypes
        self.skills = response.skills
        self.verifiedSkillsText = response.verifiedSkills.joined(separator: ", ")
        self.experienceHighlights = response.experienceHighlights
        self.education = response.education
        self.publications = response.publications
        self.verifiedFacts = response.verifiedFacts
        self.nonExperienceGuardrails = response.nonExperienceGuardrails
    }
}
