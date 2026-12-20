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
    public private(set) var isExporting: Bool = false
    public private(set) var exportedYAML: String?
    public private(set) var exportedFilename: String?
    public private(set) var exportedFileURL: URL?

    public var headline: String = ""
    public var summary: String = ""
    public var yearsOfExperienceText: String = ""
    public var yoeGreenMaxOverageText: String = "2"
    public var yoeAmberMaxOverageText: String = "4"
    public private(set) var effectiveYearsOfExperience: Int?
    public var workAuthorization: WorkAuthorization = WorkAuthorization()
    public var roleArchetypes: [RoleArchetype] = []
    public var skills: [SkillCategory] = []
    public var verifiedSkillsText: String = ""
    public var experienceHighlights: [ExperienceHighlight] = []
    public var education: [EducationEntry] = []
    public var publications: [String] = []
    public var publicationRecords: [PublicationRecord] = []
    public var optionalAcademicExperience: OptionalAcademicExperience = OptionalAcademicExperience()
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

    public var previewEffectiveYearsOfExperience: Int? {
        let trimmed = yearsOfExperienceText.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmed.isEmpty {
            guard let parsed = Double(trimmed), parsed >= 0, parsed <= 60 else {
                return nil
            }
            return Int(parsed.rounded(.toNearestOrAwayFromZero))
        }
        return effectiveYearsOfExperience
    }

    public var experienceGuardrailValidationError: String? {
        let trimmedOverride = yearsOfExperienceText.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedOverride.isEmpty {
            guard let parsed = Double(trimmedOverride), parsed >= 0, parsed <= 60 else {
                return "Years of experience override must be a number between 0 and 60."
            }
        }
        guard
            let green = Int(yoeGreenMaxOverageText.trimmingCharacters(in: .whitespacesAndNewlines)),
            (0...20).contains(green)
        else {
            return "Max Green stretch must be an integer between 0 and 20."
        }
        guard
            let amber = Int(yoeAmberMaxOverageText.trimmingCharacters(in: .whitespacesAndNewlines)),
            (0...30).contains(amber)
        else {
            return "Max Amber stretch must be an integer between 0 and 30."
        }
        if amber < green {
            return "Max Amber stretch must be greater than or equal to Max Green stretch."
        }
        return nil
    }

    public var experienceBandSummary: (green: String, amber: String, red: String)? {
        guard
            experienceGuardrailValidationError == nil,
            let effective = previewEffectiveYearsOfExperience,
            let green = Int(yoeGreenMaxOverageText.trimmingCharacters(in: .whitespacesAndNewlines)),
            let amber = Int(yoeAmberMaxOverageText.trimmingCharacters(in: .whitespacesAndNewlines))
        else {
            return nil
        }
        let maxGreen = effective + green
        let maxAmber = effective + amber
        let greenLabel = "0–\(maxGreen) yrs"
        let amberLabel = amber > green ? "\(maxGreen + 1)–\(maxAmber) yrs" : "Disabled"
        let redLabel = "\(maxAmber + 1)+ yrs"
        return (green: greenLabel, amber: amberLabel, red: redLabel)
    }

    @discardableResult
    public func saveDossier() async -> Bool {
        if let validationError = experienceGuardrailValidationError {
            self.errorMessage = validationError
            self.saveConfirmation = nil
            return false
        }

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
        let trimmedYoe = yearsOfExperienceText.trimmingCharacters(in: .whitespacesAndNewlines)
        let parsedYoe = trimmedYoe.isEmpty ? nil : Double(trimmedYoe)
        let parsedGreen = Int(yoeGreenMaxOverageText.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 2
        let parsedAmber = Int(yoeAmberMaxOverageText.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 4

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
            publicationRecords: publicationRecords,
            optionalAcademicExperience: optionalAcademicExperience,
            nonExperienceGuardrails: nonExperienceGuardrails,
            yearsOfExperience: parsedYoe,
            yoeGreenMaxOverage: parsedGreen,
            yoeAmberMaxOverage: parsedAmber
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

    @discardableResult
    public func exportYAML() async -> Bool {
        isExporting = true
        errorMessage = nil
        saveConfirmation = nil
        defer { isExporting = false }

        do {
            let exported = try await client.getDossierYAMLExport()
            let rawName = exported.filename.trimmingCharacters(in: .whitespacesAndNewlines)
            let filename = rawName.isEmpty
                ? "master_experience.yaml"
                : URL(fileURLWithPath: rawName).lastPathComponent
            let fileURL = FileManager.default.temporaryDirectory.appendingPathComponent(filename)
            try exported.yamlContent.write(to: fileURL, atomically: true, encoding: .utf8)
            self.exportedYAML = exported.yamlContent
            self.exportedFilename = filename
            self.exportedFileURL = fileURL
            self.saveConfirmation = "Exported \(filename)"
            return true
        } catch {
            self.exportedYAML = nil
            self.exportedFilename = nil
            self.exportedFileURL = nil
            self.errorMessage = error.localizedDescription
            return false
        }
    }

    private func apply(_ response: DossierResponse) {
        self.dossier = response
        self.needsOnboarding = false
        self.headline = response.headline ?? ""
        self.summary = response.summary ?? ""
        if let yoe = response.yearsOfExperience {
            self.yearsOfExperienceText = yoe.truncatingRemainder(dividingBy: 1) == 0
                ? String(Int(yoe))
                : String(yoe)
        } else {
            self.yearsOfExperienceText = ""
        }
        self.yoeGreenMaxOverageText = String(response.yoeGreenMaxOverage)
        self.yoeAmberMaxOverageText = String(response.yoeAmberMaxOverage)
        self.effectiveYearsOfExperience = response.effectiveYearsOfExperience
        self.workAuthorization = response.workAuthorization
        self.roleArchetypes = response.roleArchetypes
        self.skills = response.skills
        self.verifiedSkillsText = response.verifiedSkills.joined(separator: ", ")
        self.experienceHighlights = response.experienceHighlights
        self.education = response.education
        self.publications = response.publications
        self.publicationRecords = response.publicationRecords
        self.optionalAcademicExperience = response.optionalAcademicExperience
        self.verifiedFacts = response.verifiedFacts
        self.nonExperienceGuardrails = response.nonExperienceGuardrails
    }
}
