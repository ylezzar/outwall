#if os(iOS)
import UIKit
#elseif os(macOS)
import AppKit
#endif
import OutwallAPI
import OutwallCore
import SwiftUI
import UniformTypeIdentifiers

/// Candidate Dossier editor, non-experience guardrails viewer, Quick-Add, and YAML importer.
public struct DossierView: View {
    @Bindable public var viewModel: DossierViewModel
    @State private var isImportPresented: Bool = false
    @State private var isQuickAddPresented: Bool = false
    @State private var isExportPresented: Bool = false

    public init(viewModel: DossierViewModel) {
        self.viewModel = viewModel
    }

    public var body: some View {
        List {
            if let error = viewModel.errorMessage {
                Section {
                    Label(error, systemImage: "exclamationmark.triangle.fill")
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.crimson)
                }
            }
            if let confirmation = viewModel.saveConfirmation {
                Section {
                    Label(confirmation, systemImage: "checkmark.circle.fill")
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.emerald)
                }
            }

            if viewModel.isLoading && viewModel.dossier == nil && !viewModel.needsOnboarding {
                ProgressView("Loading Dossier…")
            } else if viewModel.needsOnboarding && viewModel.dossier == nil {
                Section("Welcome to Your Dossier") {
                    Text("No verified candidate Dossier exists yet for this user. Import your structured YAML profile or fill in details below.")
                        .font(.subheadline)
                        .foregroundStyle(OutwallTheme.slateMuted)

                    Button {
                        isImportPresented = true
                    } label: {
                        Label("Import Dossier YAML", systemImage: "doc.badge.plus")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(OutwallTheme.emerald)
                }
            }

            Section("Profile Summary") {
                TextField("Headline", text: $viewModel.headline)
                TextField("Summary", text: $viewModel.summary, axis: .vertical)
                    .lineLimit(3...6)
            }

            Section("Experience & Seniority Guardrails") {
                if let effective = viewModel.previewEffectiveYearsOfExperience {
                    HStack {
                        Text("Effective Experience")
                            .font(.subheadline)
                        Spacer()
                        Text("\(effective) yrs")
                            .font(.subheadline.monospacedDigit().weight(.semibold))
                    }
                }
                TextField(
                    viewModel.effectiveYearsOfExperience.map { "Override YoE (Auto: \($0) yrs)" }
                        ?? "Override YoE (e.g. 5.75)",
                    text: $viewModel.yearsOfExperienceText
                )
                #if os(iOS)
                .keyboardType(.decimalPad)
                #endif
                TextField("Max Green Stretch (+yrs)", text: $viewModel.yoeGreenMaxOverageText)
                #if os(iOS)
                .keyboardType(.numberPad)
                #endif
                TextField("Max Amber Stretch (+yrs)", text: $viewModel.yoeAmberMaxOverageText)
                #if os(iOS)
                .keyboardType(.numberPad)
                #endif
                if let validationError = viewModel.experienceGuardrailValidationError {
                    Text(validationError)
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.crimson)
                } else if let bands = viewModel.experienceBandSummary {
                    HStack(spacing: 8) {
                        Text("Green: \(bands.green)")
                            .font(.caption2.monospacedDigit().weight(.semibold))
                            .foregroundStyle(OutwallTheme.emerald)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(OutwallTheme.emerald.opacity(0.14), in: Capsule())
                        Text("Amber: \(bands.amber)")
                            .font(.caption2.monospacedDigit().weight(.semibold))
                            .foregroundStyle(OutwallTheme.amber)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(OutwallTheme.amber.opacity(0.14), in: Capsule())
                        Text("Red: \(bands.red)")
                            .font(.caption2.monospacedDigit().weight(.semibold))
                            .foregroundStyle(OutwallTheme.crimson)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(OutwallTheme.crimson.opacity(0.14), in: Capsule())
                    }
                }
            }

            Section("Work Authorization") {
                Toggle("US Citizen", isOn: $viewModel.workAuthorization.usCitizen)
                Toggle("Canadian Citizen", isOn: $viewModel.workAuthorization.canadianCitizen)
                Toggle("US Work Authorized", isOn: $viewModel.workAuthorization.usWorkAuthorized)
                Toggle("Canada Work Authorized", isOn: $viewModel.workAuthorization.canadaWorkAuthorized)
                Toggle("Requires Sponsorship", isOn: $viewModel.workAuthorization.requiresSponsorship)
                Toggle("Has Security Clearance", isOn: $viewModel.workAuthorization.hasSecurityClearance)
                Toggle("ITAR Eligible", isOn: $viewModel.workAuthorization.itarEligible)
            }

            Section("Verified Skills (comma-separated)") {
                TextField("e.g. Swift, Python, Kubernetes, FastAPI", text: $viewModel.verifiedSkillsText, axis: .vertical)
                    .lineLimit(2...5)
            }

            if !viewModel.roleArchetypes.isEmpty {
                Section("Role Archetypes (\(viewModel.roleArchetypes.count))") {
                    ForEach(viewModel.roleArchetypes, id: \.name) { archetype in
                        VStack(alignment: .leading, spacing: 4) {
                            Text(archetype.name)
                                .font(.subheadline.weight(.semibold))
                            if !archetype.targetTitles.isEmpty {
                                Text(archetype.targetTitles.joined(separator: ", "))
                                    .font(.caption)
                                    .foregroundStyle(OutwallTheme.slateMuted)
                            }
                        }
                    }
                }
            }

            if !viewModel.experienceHighlights.isEmpty {
                Section("Experience Highlights (\(viewModel.experienceHighlights.count))") {
                    ForEach(viewModel.experienceHighlights, id: \.role) { exp in
                        VStack(alignment: .leading, spacing: 4) {
                            Text("\(exp.role)\(exp.organization.map { " · \($0)" } ?? "")")
                                .font(.subheadline.weight(.semibold))
                            if let period = exp.period {
                                Text(period)
                                    .font(.caption)
                                    .foregroundStyle(OutwallTheme.slateMuted)
                            }
                            ForEach(exp.highlights.prefix(3), id: \.self) { bullet in
                                Text("• \(bullet)")
                                    .font(.caption)
                                    .foregroundStyle(OutwallTheme.slateText.opacity(0.9))
                            }
                        }
                        .padding(.vertical, 2)
                    }
                }
            }

            Section("Non-Experience Guardrails (\(viewModel.nonExperienceGuardrails.count))") {
                if viewModel.nonExperienceGuardrails.isEmpty {
                    Text("No do-not-claim guardrails yet.")
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.slateMuted)
                } else {
                    ForEach(viewModel.nonExperienceGuardrails, id: \.skill) { guardrail in
                        VStack(alignment: .leading, spacing: 4) {
                            HStack {
                                Text(guardrail.skill)
                                    .font(.subheadline.weight(.semibold))
                                Spacer()
                                if guardrail.doNotClaim {
                                    Text("DO NOT CLAIM")
                                        .font(.caption2.weight(.bold))
                                        .foregroundStyle(OutwallTheme.crimson)
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(OutwallTheme.crimson.opacity(0.14), in: Capsule())
                                }
                            }
                            if let reason = guardrail.reason, !reason.isEmpty {
                                Text(reason)
                                    .font(.caption)
                                    .foregroundStyle(OutwallTheme.slateMuted)
                            }
                        }
                    }
                    .onDelete { offsets in
                        viewModel.nonExperienceGuardrails.remove(atOffsets: offsets)
                    }
                }
            }

            if !viewModel.verifiedFacts.isEmpty {
                Section("Verified Facts (\(viewModel.verifiedFacts.count))") {
                    ForEach(viewModel.verifiedFacts) { fact in
                        VStack(alignment: .leading, spacing: 2) {
                            Text(fact.statement)
                                .font(.caption)
                            Text(fact.category)
                                .font(.caption2)
                                .foregroundStyle(OutwallTheme.slateMuted)
                        }
                    }
                    .onDelete { offsets in
                        viewModel.verifiedFacts.remove(atOffsets: offsets)
                    }
                }
            }
        }
        .navigationTitle("Dossier")
        .toolbar {
            ToolbarItemGroup(placement: .automatic) {
                Button {
                    isQuickAddPresented = true
                } label: {
                    Label("Quick Add", systemImage: "plus.circle")
                }

                Button {
                    isImportPresented = true
                } label: {
                    Label("Import YAML", systemImage: "square.and.arrow.down")
                }

                Button {
                    Task {
                        if await viewModel.exportYAML() {
                            isExportPresented = true
                        }
                    }
                } label: {
                    Label(
                        viewModel.isExporting ? "Exporting…" : "Export YAML",
                        systemImage: "square.and.arrow.up"
                    )
                }
                .disabled(viewModel.isExporting)

                Button(viewModel.isSaving ? "Saving…" : "Save") {
                    Task { _ = await viewModel.saveDossier() }
                }
                .disabled(viewModel.isSaving)
            }
        }
        .refreshable {
            await viewModel.loadDossier()
        }
        .task {
            if viewModel.dossier == nil && !viewModel.needsOnboarding {
                await viewModel.loadDossier()
            }
        }
        .sheet(isPresented: $isQuickAddPresented) {
            DossierQuickAddSheet(viewModel: viewModel)
        }
        .sheet(isPresented: $isImportPresented) {
            DossierYAMLImportSheet(viewModel: viewModel)
        }
        .sheet(isPresented: $isExportPresented) {
            DossierYAMLExportSheet(viewModel: viewModel)
        }
    }
}

private struct DossierQuickAddSheet: View {
    @Bindable var viewModel: DossierViewModel
    @Environment(\.dismiss) private var dismiss

    @State private var skillCategory: String = "Additional"
    @State private var skill: String = ""
    @State private var factStatement: String = ""
    @State private var guardrailSkill: String = ""
    @State private var guardrailReason: String = ""

    var body: some View {
        NavigationStack {
            Form {
                Section("Add Verified Skill") {
                    TextField("Category (e.g. Languages)", text: $skillCategory)
                    TextField("Skill (e.g. Rust)", text: $skill)
                }
                Section("Add Verified Fact") {
                    TextField("Grounded fact statement", text: $factStatement, axis: .vertical)
                }
                Section("Add Non-Experience Guardrail (Do Not Claim)") {
                    TextField("Skill or domain", text: $guardrailSkill)
                    TextField("Constraint / reason", text: $guardrailReason)
                }
            }
            .navigationTitle("Quick Add to Dossier")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Add") {
                        Task {
                            if await viewModel.quickAppend(
                                skillCategory: skillCategory,
                                skill: skill,
                                factStatement: factStatement,
                                guardrailSkill: guardrailSkill,
                                guardrailReason: guardrailReason
                            ) {
                                dismiss()
                            }
                        }
                    }
                    .disabled(viewModel.isSaving)
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 460, minHeight: 380)
        #endif
    }
}

private struct DossierYAMLExportSheet: View {
    @Bindable var viewModel: DossierViewModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: 12) {
                if let error = viewModel.errorMessage {
                    Label(error, systemImage: "exclamationmark.triangle.fill")
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.crimson)
                }

                if let exportedYAML = viewModel.exportedYAML {
                    TextEditor(text: .constant(exportedYAML))
                        .font(.system(.caption, design: .monospaced))
                        .padding(8)
                        .background(OutwallTheme.surfaceElevated, in: RoundedRectangle(cornerRadius: 8))
                        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(OutwallTheme.border, lineWidth: 1))
                }

                HStack {
                    Button {
                        Self.copyToPasteboard(viewModel.exportedYAML ?? "")
                        viewModel.saveConfirmation = "Copied YAML to the clipboard"
                    } label: {
                        Label("Copy YAML", systemImage: "doc.on.doc")
                    }
                    .buttonStyle(.bordered)
                    .disabled(viewModel.exportedYAML == nil)

                    Spacer()

                    if let fileURL = viewModel.exportedFileURL {
                        ShareLink(item: fileURL) {
                            Label("Share / Save YAML", systemImage: "square.and.arrow.up")
                        }
                        .buttonStyle(.borderedProminent)
                    }
                }
            }
            .padding(16)
            .navigationTitle("Export Dossier YAML")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 560, minHeight: 460)
        #endif
    }

    private static func copyToPasteboard(_ text: String) {
        #if os(iOS)
        UIPasteboard.general.string = text
        #elseif os(macOS)
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
        #endif
    }
}

private struct DossierYAMLImportSheet: View {
    @Bindable var viewModel: DossierViewModel
    @Environment(\.dismiss) private var dismiss
    @State private var isFilePickerPresented: Bool = false

    private var allowedTypes: [UTType] {
        var types: [UTType] = [.plainText]
        if let yaml = UTType(filenameExtension: "yaml") { types.append(yaml) }
        if let yml = UTType(filenameExtension: "yml") { types.append(yml) }
        return types
    }

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Button {
                        isFilePickerPresented = true
                    } label: {
                        Label("Choose .yaml File", systemImage: "folder")
                    }
                    .buttonStyle(.bordered)
                    Spacer()
                }

                if let error = viewModel.errorMessage {
                    Label(error, systemImage: "exclamationmark.triangle.fill")
                        .font(.caption)
                        .foregroundStyle(OutwallTheme.crimson)
                }

                TextEditor(text: $viewModel.yamlDraft)
                    .font(.system(.caption, design: .monospaced))
                    .padding(8)
                    .background(OutwallTheme.surfaceElevated, in: RoundedRectangle(cornerRadius: 8))
                    .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(OutwallTheme.border, lineWidth: 1))
            }
            .padding(16)
            .navigationTitle("Import Dossier YAML")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(viewModel.isSaving ? "Importing…" : "Import") {
                        Task {
                            if await viewModel.importYAML() {
                                dismiss()
                            }
                        }
                    }
                    .disabled(viewModel.isSaving || viewModel.yamlDraft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
            .fileImporter(
                isPresented: $isFilePickerPresented,
                allowedContentTypes: allowedTypes,
                allowsMultipleSelection: false
            ) { result in
                guard case .success(let urls) = result, let url = urls.first else { return }
                let scoped = url.startAccessingSecurityScopedResource()
                defer {
                    if scoped { url.stopAccessingSecurityScopedResource() }
                }
                if let contents = try? String(contentsOf: url, encoding: .utf8) {
                    viewModel.yamlDraft = contents
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 560, minHeight: 460)
        #endif
    }
}
