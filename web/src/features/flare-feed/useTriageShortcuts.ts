import { useEffect } from "react";
import type { JobSummaryResponse, ManualTriageStatus } from "../../api/types";

interface UseTriageShortcutsOptions {
  jobs: JobSummaryResponse[];
  selectedJobId: string | null;
  onSelectJob: (jobId: string | null) => void;
  onTriage: (jobId: string, status: ManualTriageStatus) => void;
  onFocusSearch: () => void;
  onCloseMobileDetail?: () => void;
  enabled?: boolean;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (
    target.tagName === "INPUT" ||
    target.tagName === "TEXTAREA" ||
    target.tagName === "SELECT" ||
    target.isContentEditable
  ) {
    return true;
  }
  return Boolean(target.closest("[contenteditable='true']"));
}

export function useTriageShortcuts({
  jobs,
  selectedJobId,
  onSelectJob,
  onTriage,
  onFocusSearch,
  onCloseMobileDetail,
  enabled = true,
}: UseTriageShortcutsOptions) {
  useEffect(() => {
    if (!enabled) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (document.querySelector("[role='dialog']")) return;

      if (event.key === "Escape") {
        onCloseMobileDetail?.();
        return;
      }

      if (isEditableTarget(event.target)) {
        return;
      }

      const key = event.key.toLowerCase();
      if (event.key === "/") {
        event.preventDefault();
        onFocusSearch();
        return;
      }

      if (jobs.length === 0) return;
      const currentIndex = selectedJobId
        ? jobs.findIndex((job) => job.id === selectedJobId)
        : -1;

      if (key === "j") {
        event.preventDefault();
        const nextIndex =
          currentIndex < 0
            ? 0
            : Math.min(jobs.length - 1, currentIndex + 1);
        onSelectJob(jobs[nextIndex].id);
        return;
      }

      if (key === "k") {
        event.preventDefault();
        const prevIndex =
          currentIndex < 0 ? 0 : Math.max(0, currentIndex - 1);
        onSelectJob(jobs[prevIndex].id);
        return;
      }

      const activeJob = currentIndex >= 0 ? jobs[currentIndex] : null;
      if (!activeJob) return;

      if (key === "s") {
        event.preventDefault();
        onTriage(activeJob.id, "saved");
      } else if (key === "a") {
        event.preventDefault();
        onTriage(activeJob.id, "applied");
      } else if (key === "x") {
        event.preventDefault();
        const remaining = jobs.filter((item) => item.id !== activeJob.id);
        const nextJob =
          remaining[Math.min(currentIndex, remaining.length - 1)] ?? null;
        onTriage(activeJob.id, "dismissed");
        onSelectJob(nextJob ? nextJob.id : null);
      } else if (key === "o") {
        event.preventDefault();
        window.open(activeJob.url, "_blank", "noopener,noreferrer");
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [
    enabled,
    jobs,
    selectedJobId,
    onSelectJob,
    onTriage,
    onFocusSearch,
    onCloseMobileDetail,
  ]);
}
