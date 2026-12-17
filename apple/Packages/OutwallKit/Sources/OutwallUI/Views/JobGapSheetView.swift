import OutwallCore
import SwiftUI

/// Focused modal sheet presenting full JD, Stage-3 gap analysis, salary vs. floor, and quick triage.
public struct JobGapSheetView: View {
    @Bindable public var detailVM: JobDetailViewModel
    @Bindable public var inbox: FlareInboxViewModel
    @FocusState private var isSheetTextFocused: Bool
    @Environment(\.dismiss) private var dismiss

    public init(detailVM: JobDetailViewModel, inbox: FlareInboxViewModel) {
        self.detailVM = detailVM
        self.inbox = inbox
    }

    public var body: some View {
        NavigationStack {
            JobDetailView(
                detailVM: detailVM,
                inbox: inbox,
                isTextInputFocused: $isSheetTextFocused,
                onOpenGapSheet: {}
            )
            .navigationTitle(detailVM.detail?.title ?? "JD + Gap Sheet")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") {
                        dismiss()
                    }
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 640, minHeight: 560)
        #endif
    }
}
