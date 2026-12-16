import { X } from "lucide-react";
import { useEffect } from "react";

interface ShortcutsModalProps {
  open: boolean;
  onClose: () => void;
}

const SHORTCUTS = [
  { key: "j", description: "Select next job in list" },
  { key: "k", description: "Select previous job in list" },
  { key: "s", description: "Save selected job" },
  { key: "a", description: "Mark selected job as Applied" },
  { key: "x", description: "Dismiss selected job and advance" },
  { key: "o", description: "Open original ATS posting in a new tab" },
  { key: "/", description: "Focus search filter" },
  { key: "?", description: "Toggle this shortcuts guide" },
  { key: "Esc", description: "Close overlay or detail drawer" },
];

export function ShortcutsModal({ open, onClose }: ShortcutsModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="shortcuts-modal-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-xl border border-slate-800 bg-[#0f172a] p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2
              id="shortcuts-modal-title"
              className="text-sm font-semibold text-slate-100"
            >
              Keyboard Shortcuts
            </h2>
            <p className="text-xs text-slate-400">
              Disabled automatically while typing in inputs or notes.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close shortcuts dialog"
            className="rounded-md p-1 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <ul className="divide-y divide-slate-800/80">
          {SHORTCUTS.map((item) => (
            <li
              key={item.key}
              className="flex items-center justify-between py-2 text-xs"
            >
              <span className="text-slate-300">{item.description}</span>
              <kbd className="font-mono-tabular rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[11px] font-semibold text-slate-200">
                {item.key}
              </kbd>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
