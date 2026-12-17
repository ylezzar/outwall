import { AlertTriangle, Loader2, RotateCcw } from "lucide-react";

interface GeneratingStepProps {
  title?: string;
  errorMessage?: string | null;
  onRetry?: () => void;
  onBack?: () => void;
}

export function GeneratingStep({
  title = "Drafting tailored 1-page resume & compiling Typst PDF...",
  errorMessage,
  onRetry,
  onBack,
}: GeneratingStepProps) {
  if (errorMessage) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-rose-500/40 bg-rose-950/35 p-6"
      >
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
          <div className="space-y-3">
            <div>
              <h3 className="text-sm font-semibold text-rose-200">
                Resume generation failed
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-rose-100/90">
                {errorMessage}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {onRetry && (
                <button
                  type="button"
                  onClick={onRetry}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-rose-500/20 px-3 py-1.5 text-xs font-medium text-rose-100 ring-1 ring-rose-500/40 hover:bg-rose-500/30"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Retry Generation
                </button>
              )}
              {onBack && (
                <button
                  type="button"
                  onClick={onBack}
                  className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                >
                  Back to Skill Check
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-slate-800 bg-[#0f172a] px-6 py-16 text-center">
      <Loader2 className="h-8 w-8 animate-spin text-emerald-400" />
      <p className="mt-4 text-sm font-semibold text-slate-100">{title}</p>
      <p className="mt-1.5 max-w-md text-xs text-slate-400">
        Verifying Dossier guardrails, checking for zero ungrounded metrics, and
        enforcing the strict 1-page Typst layout gate.
      </p>
    </div>
  );
}
