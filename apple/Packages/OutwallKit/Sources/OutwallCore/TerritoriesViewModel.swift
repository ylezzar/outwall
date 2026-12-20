import Foundation
import Observation
import OutwallAPI

/// Editable draft representation for a target territory and regional salary floor.
public struct TerritoryDraft: Identifiable, Sendable, Equatable {
    public let id: UUID
    public var slug: String
    public var label: String
    public var country: String
    public var currency: String
    public var minBaseSalaryText: String
    public var priorityText: String
    public var patternsText: String
    public var excludePatternsText: String
    public var stateAbbrev: String
    public var ambiguousCityJson: [String: JSONValue]
    public var remoteOnly: Bool

    public init(
        id: UUID = UUID(),
        slug: String = "",
        label: String = "",
        country: String = "CA",
        currency: String = "CAD",
        minBaseSalaryText: String = "190000",
        priorityText: String = "100",
        patternsText: String = "",
        excludePatternsText: String = "",
        stateAbbrev: String = "",
        ambiguousCityJson: [String: JSONValue] = [:],
        remoteOnly: Bool = false
    ) {
        self.id = id
        self.slug = slug
        self.label = label
        self.country = country
        self.currency = currency
        self.minBaseSalaryText = minBaseSalaryText
        self.priorityText = priorityText
        self.patternsText = patternsText
        self.excludePatternsText = excludePatternsText
        self.stateAbbrev = stateAbbrev
        self.ambiguousCityJson = ambiguousCityJson
        self.remoteOnly = remoteOnly
    }

    public init(from response: TerritoryResponse) {
        self.id = UUID()
        self.slug = response.slug
        self.label = response.label
        self.country = response.country
        self.currency = response.currency
        self.minBaseSalaryText = String(response.minBaseSalary)
        self.priorityText = String(response.priority)
        self.patternsText = response.patternsJson.joined(separator: ", ")
        self.excludePatternsText = response.excludePatternsJson.joined(separator: ", ")
        self.stateAbbrev = response.stateAbbrev ?? ""
        self.ambiguousCityJson = response.ambiguousCityJson
        self.remoteOnly = response.remoteOnly
    }

    public func toUpsert() -> TerritoryUpsert? {
        let trimmedSlug = slug.trimmingCharacters(in: .whitespacesAndNewlines)
        let trimmedLabel = label.trimmingCharacters(in: .whitespacesAndNewlines)
        let trimmedCountry = country.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let trimmedCurrency = currency.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        guard !trimmedSlug.isEmpty,
              !trimmedLabel.isEmpty,
              !trimmedCountry.isEmpty,
              !trimmedCurrency.isEmpty,
              let minSalary = Int(minBaseSalaryText.trimmingCharacters(in: .whitespacesAndNewlines)),
              minSalary > 0
        else {
            return nil
        }

        let priority = Int(priorityText.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 100
        let patterns = Self.parseCSV(patternsText)
        let excludes = Self.parseCSV(excludePatternsText)
        let state = stateAbbrev.trimmingCharacters(in: .whitespacesAndNewlines)

        return TerritoryUpsert(
            slug: trimmedSlug,
            label: trimmedLabel,
            country: trimmedCountry,
            currency: trimmedCurrency,
            minBaseSalary: minSalary,
            priority: priority,
            patternsJson: patterns,
            excludePatternsJson: excludes,
            ambiguousCityJson: ambiguousCityJson,
            stateAbbrev: state.isEmpty ? nil : state,
            remoteOnly: remoteOnly
        )
    }

    private static func parseCSV(_ text: String) -> [String] {
        text.split(separator: ",")
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
    }
}

/// Manages Territories and regional minimum base compensation floors (`GET/PUT /api/v1/territories`).
@MainActor
@Observable
public final class TerritoriesViewModel {
    public var drafts: [TerritoryDraft] = []
    public private(set) var isLoading: Bool = false
    public private(set) var isSaving: Bool = false
    public var errorMessage: String?
    public var saveConfirmation: String?

    public var onTerritoriesSaved: (@MainActor () async -> Void)?

    public static let remoteCanadaPatterns: [String] = [
        "canada",
        "british columbia",
        "alberta",
        "saskatchewan",
        "manitoba",
        "ontario",
        "quebec",
        "québec",
        "new brunswick",
        "nova scotia",
        "prince edward island",
        "newfoundland"
    ]

    public static let remoteUSPatterns: [String] = [
        "united states",
        "usa",
        "u.s.a.",
        "u.s.",
        "us"
    ]

    public var hasRemoteCanada: Bool {
        drafts.contains {
            $0.slug.trimmingCharacters(in: .whitespacesAndNewlines) == "remote_canada"
        }
    }

    public var hasRemoteUS: Bool {
        drafts.contains {
            $0.slug.trimmingCharacters(in: .whitespacesAndNewlines) == "remote_us"
        }
    }

    private let client: any OutwallAPIClientProtocol

    public init(client: any OutwallAPIClientProtocol) {
        self.client = client
    }

    public func loadTerritories() async {
        isLoading = true
        errorMessage = nil
        saveConfirmation = nil
        defer { isLoading = false }

        do {
            let response = try await client.listTerritories()
            self.drafts = response.map(TerritoryDraft.init(from:))
        } catch {
            self.errorMessage = error.localizedDescription
        }
    }

    public func addDraft(_ draft: TerritoryDraft) {
        drafts.append(draft)
        saveConfirmation = nil
        errorMessage = nil
    }

    public func addRemoteCanadaPreset() {
        guard !hasRemoteCanada else { return }
        addDraft(
            TerritoryDraft(
                slug: "remote_canada",
                label: "Remote - Canada",
                country: "CA",
                currency: "CAD",
                minBaseSalaryText: "155000",
                priorityText: "7",
                patternsText: Self.remoteCanadaPatterns.joined(separator: ", "),
                excludePatternsText: "",
                stateAbbrev: "",
                ambiguousCityJson: [:],
                remoteOnly: true
            )
        )
    }

    public func addRemoteUSPreset() {
        guard !hasRemoteUS else { return }
        addDraft(
            TerritoryDraft(
                slug: "remote_us",
                label: "Remote - US",
                country: "US",
                currency: "USD",
                minBaseSalaryText: "165000",
                priorityText: "8",
                patternsText: Self.remoteUSPatterns.joined(separator: ", "),
                excludePatternsText: "",
                stateAbbrev: "",
                ambiguousCityJson: [:],
                remoteOnly: true
            )
        )
    }

    public func updateDraft(_ draft: TerritoryDraft) {
        if let index = drafts.firstIndex(where: { $0.id == draft.id }) {
            drafts[index] = draft
            saveConfirmation = nil
            errorMessage = nil
        }
    }

    public func removeDraft(id: UUID) {
        drafts.removeAll { $0.id == id }
        saveConfirmation = nil
    }

    @discardableResult
    public func saveTerritories() async -> Bool {
        errorMessage = nil
        saveConfirmation = nil

        var upserts: [TerritoryUpsert] = []
        for draft in drafts {
            guard let item = draft.toUpsert() else {
                errorMessage = "Each territory requires a non-empty slug, label, country, currency, and positive min base salary."
                return false
            }
            upserts.append(item)
        }

        isSaving = true
        defer { isSaving = false }

        do {
            let saved = try await client.replaceTerritories(TerritoryBulkUpdateRequest(territories: upserts))
            self.drafts = saved.map(TerritoryDraft.init(from:))
            self.saveConfirmation = "Saved \(saved.count) territories"
            await onTerritoriesSaved?()
            return true
        } catch {
            self.errorMessage = error.localizedDescription
            return false
        }
    }
}
