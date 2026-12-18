import { AlertTriangle, Loader2, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { useDeleteCompany } from "../../api/queries";
import type { CompanyResponse } from "../../api/types";

interface DeleteCompanyDialogProps {
  company: CompanyResponse | null;
  onClose: () => void;
  onDeleted?: (companyId: string) => void;
}

export function DeleteCompanyDialog({
  company,
  onClose,
  onDeleted,
}: DeleteCompanyDialogProps) {
  const [error, setError] = useState<string | null>(null);
  const deleteMutation = useDeleteCompany();

  useEffect(() => {
    if (!company) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !deleteMutation.isPending) {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [company, deleteMutation.isPending, onClose]);

  if (!company) return null;

  const handleConfirm = async () => {
    setError(null);
    try {
      await deleteMutation.mutateAsync(company.id);
      onDeleted?.(company.id);
      onClose();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : "Failed to delete company portal.",
      );
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="delete-company-dialog-title"
      onClick={() => {
        if (!deleteMutation.isPending) onClose();
      }}
    >
      <div
        className="w-full max-w-md rounded-xl border border-slate-800 bg-[#0f172a] p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/15 p-2 text-rose-400">
              <AlertTriangle className="h-4 w-4" />
            </div>
            <div>
              <h2
                id="delete-company-dialog-title"
                className="text-sm font-semibold text-slate-100"
              >
                Delete {company.name}?
              </h2>
              <p className="font-mono-tabular text-xs text-slate-400">
                {company.id} · {company.connector_type}
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={deleteMutation.isPending}
            onClick={onClose}
            aria-label="Close delete confirmation"
            className="rounded-md p-1 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-4 rounded-lg border border-rose-500/30 bg-rose-950/35 p-3 text-xs leading-relaxed text-rose-200">
          Deleting <strong className="text-rose-100">{company.name}</strong>{" "}
          removes this ATS portal configuration and{" "}
          <strong className="text-rose-100">
            cascades to delete all of its ingested jobs
          </strong>{" "}
          (along with saved triage states and tailored resume sessions linked to
          those jobs). This action cannot be undone.
        </div>

        {error && (
          <div
            role="alert"
            className="mt-3 rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-200"
          >
            {error}
          </div>
        )}

        <div className="mt-5 flex items-center justify-end gap-2">
          <button
            type="button"
            disabled={deleteMutation.isPending}
            onClick={onClose}
            className="rounded-lg border border-slate-800 bg-[#090d16] px-3.5 py-2 text-xs font-medium text-slate-300 transition hover:border-slate-700 hover:text-slate-100"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={deleteMutation.isPending}
            onClick={() => void handleConfirm()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-rose-500 disabled:opacity-50"
          >
            {deleteMutation.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Trash2 className="h-3.5 w-3.5" />
            )}
            {deleteMutation.isPending ? "Deleting..." : "Delete Company"}
          </button>
        </div>
      </div>
    </div>
  );
}
