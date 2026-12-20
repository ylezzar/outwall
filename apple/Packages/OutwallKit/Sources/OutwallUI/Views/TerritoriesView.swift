import OutwallCore
import SwiftUI

/// Regional Territories and minimum base compensation floor editor (`GET/PUT /api/v1/territories`).
public struct TerritoriesView: View {
    @Bindable public var viewModel: TerritoriesViewModel
    @State private var editingDraft: TerritoryDraft?

    public init(viewModel: TerritoriesViewModel) {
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

            if viewModel.isLoading && viewModel.drafts.isEmpty {
                ProgressView("Loading Territories…")
            } else if viewModel.drafts.isEmpty {
                ContentUnavailableView(
                    "No Territories Configured",
                    systemImage: "map",
                    description: Text("Add target locations paired with tax and cost-of-living minimum base salary floors.")
                )
            } else {
                ForEach(viewModel.drafts) { draft in
                    Button {
                        editingDraft = draft
                    } label: {
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Text(draft.label)
                                    .font(.headline)
                                    .foregroundStyle(OutwallTheme.slateText)
                                if draft.remoteOnly {
                                    Text("Remote Only")
                                        .font(.caption2.weight(.semibold))
                                        .foregroundStyle(OutwallTheme.emerald)
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(OutwallTheme.emerald.opacity(0.12), in: Capsule())
                                }
                                Spacer()
                                Text("\(draft.currency) \(draft.minBaseSalaryText)")
                                    .font(.subheadline.monospacedDigit().weight(.semibold))
                                    .foregroundStyle(OutwallTheme.emerald)
                            }
                            Text("Slug: \(draft.slug) • Country: \(draft.country) • Priority: \(draft.priorityText)")
                                .font(.caption.monospacedDigit())
                                .foregroundStyle(OutwallTheme.slateMuted)
                            if !draft.patternsText.isEmpty {
                                Text("Match: \(draft.patternsText)")
                                    .font(.caption2)
                                    .foregroundStyle(OutwallTheme.slateMuted)
                                    .lineLimit(2)
                            }
                        }
                        .padding(.vertical, 4)
                    }
                    .swipeActions(edge: .trailing) {
                        Button(role: .destructive) {
                            viewModel.removeDraft(id: draft.id)
                        } label: {
                            Label("Delete", systemImage: "trash")
                        }
                    }
                }
            }
        }
        .navigationTitle("Territories")
        .toolbar {
            ToolbarItemGroup(placement: .automatic) {
                if !viewModel.hasRemoteCanada {
                    Button {
                        viewModel.addRemoteCanadaPreset()
                    } label: {
                        Label("Add Remote - Canada", systemImage: "globe")
                    }
                }

                if !viewModel.hasRemoteUS {
                    Button {
                        viewModel.addRemoteUSPreset()
                    } label: {
                        Label("Add Remote - US", systemImage: "globe")
                    }
                }

                Button {
                    editingDraft = TerritoryDraft()
                } label: {
                    Label("Add Territory", systemImage: "plus")
                }

                Button(viewModel.isSaving ? "Saving…" : "Save") {
                    Task { _ = await viewModel.saveTerritories() }
                }
                .disabled(viewModel.isSaving)
            }
        }
        .refreshable {
            await viewModel.loadTerritories()
        }
        .task {
            if viewModel.drafts.isEmpty {
                await viewModel.loadTerritories()
            }
        }
        .sheet(item: $editingDraft) { draft in
            TerritoryEditorSheet(
                draft: draft,
                isNew: !viewModel.drafts.contains(where: { $0.id == draft.id }),
                onSave: { updated in
                    if viewModel.drafts.contains(where: { $0.id == updated.id }) {
                        viewModel.updateDraft(updated)
                    } else {
                        viewModel.addDraft(updated)
                    }
                }
            )
        }
    }
}

private struct TerritoryEditorSheet: View {
    @State var draft: TerritoryDraft
    let isNew: Bool
    let onSave: (TerritoryDraft) -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section("Region Identity") {
                    TextField("Slug (e.g. toronto)", text: $draft.slug)
                        #if os(iOS)
                        .textInputAutocapitalization(.never)
                        #endif
                        .autocorrectionDisabled()
                    TextField("Label (e.g. Toronto, ON)", text: $draft.label)
                    TextField("Country Code (e.g. CA, US)", text: $draft.country)
                    TextField("State / Province Abbrev (optional)", text: $draft.stateAbbrev)
                }

                Section("Compensation Floor & Priority") {
                    TextField("Currency (e.g. CAD, USD)", text: $draft.currency)
                    TextField("Min Base Salary (e.g. 190000)", text: $draft.minBaseSalaryText)
                        #if os(iOS)
                        .keyboardType(.numberPad)
                        #endif
                    TextField("Priority (lower wins tie-breaks)", text: $draft.priorityText)
                        #if os(iOS)
                        .keyboardType(.numberPad)
                        #endif
                }

                Section("Location Patterns (comma-separated)") {
                    TextField("Match patterns (e.g. toronto, ontario)", text: $draft.patternsText)
                    TextField("Exclude patterns (e.g. intern, contract)", text: $draft.excludePatternsText)
                    Toggle("Remote Only", isOn: $draft.remoteOnly)
                }
            }
            .navigationTitle(isNew ? "Add Territory" : "Edit Territory")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") {
                        onSave(draft)
                        dismiss()
                    }
                    .disabled(draft.toUpsert() == nil)
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 460, minHeight: 420)
        #endif
    }
}
