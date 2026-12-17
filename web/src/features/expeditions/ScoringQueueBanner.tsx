import { Loader2, Pause, Play, RotateCcw, Timer } from "lucide-react";
import { useState } from "react";
import { ApiError } from "../../api/client";
import {
  usePauseScoringQueue,
  useResumeScoringQueue,
  useRetryFailedScoringQueue,
} from "../../api/queries";
import type { ScoringQueueStatusResponse } from "../../api/types";

interface ScoringQueueBannerProps {
  queue: ScoringQueueStatusResponse;
}

export function ScoringQueueBanner({ queue }: ScoringQueueBannerProps) {
  const pauseMutation = usePauseScoringQueue();
  const resumeMutation = useResumeScoringQueue();
  const retryMutation = useRetryFailedScoringQueue();
  const [actionError, setActionError] = useState<string | null>(null);

  const hasVisibleWork =
    queue.queued_count > 0 ||
    queue.in_flight_count > 0 ||
    queue.failed_count > 0 ||
    queue.paused ||
    queue.status === "running" ||
    queue.status === "cooling_down";

  if (!hasVisibleWork) {
    return null;
  }

  const handlePause = async () => {
    setActionError(null);
    try {
      await pauseMutation.mutateAsync();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.detail : "Failed to pause queue.");
    }
  };

  const handleResume = async (resetCooldown = false) => {
    setActionError(null);
    try {
      await resumeMutation.mutateAsync({ reset_cooldown: resetCooldown });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.detail : "Failed to resume queue.");
    }
  };

  const handleRetryFailed = async () => {
    setActionError(null);
    try {
      await retryMutation.mutateAsync();
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.detail : "Failed to retry failed items.",
      );
    }
  };

  const isCoolingDown = queue.status === "cooling_down";
  const isPaused = queue.paused || queue.status === "paused";
  const borderClass = isCoolingDown
    ? "border-amber-500/40 bg-amber-950/30"
    : isPaused
      ? "border-slate-700 bg-slate-900/80"
      : "border-emerald-500/35 bg-emerald-950/25";

  return (
    <section
      aria-label="Background Scoring Queue"
      className={`rounded-xl border px-4 py-3 ${borderClass}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-slate-100">
            {queue.status === "running" && (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-emerald-400" />
            )}
            {isCoolingDown && <Timer className="h-3.5 w-3.5 text-amber-400" />}
            <span>
              {isPaused
                ? "Scoring Queue Paused"
                : isCoolingDown
                  ? "Rate-Limit Cooldown"
                  : queue.status === "running"
                    ? "Background Scoring Active"
                    : "Background Scoring Queue"}
            </span>
            {queue.active_provider && queue.active_model && (
              <span className="font-mono-tabular rounded bg-slate-900/90 px-2 py-0.5 text-[11px] font-normal text-slate-300">
                {queue.active_provider}:{queue.active_model}
              </span>
            )}
          </div>

          <div className="font-mono-tabular flex flex-wrap items-center gap-3 text-xs text-slate-300">
            <span>Queued: {queue.queued_count}</span>
            <span>In flight: {queue.in_flight_count}</span>
            <span>Completed: {queue.completed_in_run}</span>
            {queue.failed_count > 0 && (
              <span className="text-rose-300">Failed: {queue.failed_count}</span>
            )}
            {isCoolingDown && queue.cooldown_until && (
              <span className="text-amber-300">
                Resumes at {new Date(queue.cooldown_until).toLocaleTimeString()}
              </span>
            )}
          </div>

          {queue.last_error && (
            <div className="text-xs text-amber-200/90">{queue.last_error}</div>
          )}
          {actionError && <div className="text-xs text-rose-300">{actionError}</div>}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isPaused ? (
            <button
              type="button"
              disabled={resumeMutation.isPending}
              onClick={() => void handleResume(false)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              Resume Queue
            </button>
          ) : (
            <button
              type="button"
              disabled={pauseMutation.isPending}
              onClick={() => void handlePause()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-slate-600 disabled:opacity-50"
            >
              <Pause className="h-3.5 w-3.5" />
              Pause Queue
            </button>
          )}

          {isCoolingDown && !isPaused && (
            <button
              type="button"
              disabled={resumeMutation.isPending}
              onClick={() => void handleResume(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-xs font-medium text-amber-200 transition hover:bg-amber-500/25 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              Retry Now
            </button>
          )}

          {queue.failed_count > 0 && (
            <button
              type="button"
              disabled={retryMutation.isPending}
              onClick={() => void handleRetryFailed()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-200 transition hover:bg-rose-500/25 disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Retry Failed ({queue.failed_count})
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
