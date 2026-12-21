import { X } from "lucide-react";
import { useEffect } from "react";

interface DismissAllDialogProps {
  tabLabel: string;
  count: number;
  filters: string[];
  isPending: boolean;
  error: string | null;
  onCancel: () => void;
  onConfirm: () => void;
}

export function DismissAllDialog({
  tabLabel,
  count,
  filters,
  isPending,
  error,
  onCancel,
  onConfirm,
}: DismissAllDialogProps) {
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isPending) {
        event.preventDefault();
        onCancel();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isPending, onCancel]);

  const roleWord = count === 1 ? "role" : "roles";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="dismiss-all-title"
        className="w-full max-w-md rounded-xl border border-slate-700 bg-[#0f172a] p-5 shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3">
          <h2
            id="dismiss-all-title"
            className="text-base font-semibold text-slate-50"
          >
            Dismiss all remaining roles?
          </h2>
          <button
            type="button"
            aria-label="Close"
            onClick={onCancel}
            disabled={isPending}
            className="rounded p-1 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100 disabled:opacity-40"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <p className="mt-2 text-sm text-slate-300">
          {filters.length > 0
            ? `Dismiss ${count} ${roleWord} from ${tabLabel} with these active filters:`
            : `Dismiss ${count} ${roleWord} from ${tabLabel} across all pages.`}
        </p>

        {filters.length > 0 && (
          <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-slate-300">
            {filters.map((label) => (
              <li key={label}>{label}</li>
            ))}
          </ul>
        )}

        <p className="mt-3 text-xs text-slate-400">
          Dismissed roles leave the Flare Feed and stay in the database as
          dismissed. This action cannot be undone here.
        </p>

        {error && (
          <div
            role="alert"
            className="mt-3 rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-1.5 text-xs text-rose-200"
          >
            {error}
          </div>
        )}

        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            autoFocus
            onClick={onCancel}
            disabled={isPending}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-800 disabled:opacity-40"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={isPending}
            className="rounded-lg border border-rose-500/50 bg-rose-600/80 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-rose-600 disabled:opacity-50"
          >
            {isPending ? "Dismissing..." : `Dismiss ${count} ${roleWord}`}
          </button>
        </div>
      </div>
    </div>
  );
}
