import { FileText } from "lucide-react";
import { useEffect, useRef } from "react";
import type { JobSummaryResponse } from "../../api/types";
import { FlareBadge } from "../../components/FlareBadge";
import { formatPostedDate, formatSalaryRange } from "../../lib/format";

interface JobListItemProps {
  job: JobSummaryResponse;
  companyName: string;
  selected: boolean;
  onSelect: (jobId: string) => void;
}

export function JobListItem({
  job,
  companyName,
  selected,
  onSelect,
}: JobListItemProps) {
  const buttonRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (selected && buttonRef.current?.scrollIntoView) {
      buttonRef.current.scrollIntoView({ block: "nearest" });
    }
  }, [selected]);

  const salaryText = formatSalaryRange(
    job.salary_min,
    job.salary_max,
    job.salary_currency,
    job.salary_raw,
  );

  return (
    <button
      ref={buttonRef}
      type="button"
      onClick={() => onSelect(job.id)}
      data-job-id={job.id}
      aria-selected={selected}
      className={`w-full border-b border-slate-800/80 px-4 py-3.5 text-left transition ${
        selected
          ? "bg-slate-800/75 ring-1 ring-inset ring-emerald-500/40"
          : "hover:bg-slate-900/80"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <span className="font-medium text-slate-200">{companyName}</span>
            <span>·</span>
            <span className="truncate">{job.location_raw}</span>
          </div>
          <h3 className="mt-1 truncate text-sm font-semibold text-slate-100">
            {job.title}
          </h3>
        </div>
        <FlareBadge
          flare={job.flare}
          score={job.ai_score ?? job.pre_score}
          compact
        />
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
        {job.matched_territory && (
          <span className="rounded bg-slate-900 px-1.5 py-0.5 text-slate-300 ring-1 ring-slate-800">
            {job.matched_territory}
          </span>
        )}
        {job.workplace_type === "remote" && (
          <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-medium text-sky-300 ring-1 ring-sky-500/30">
            Remote
          </span>
        )}
        {job.workplace_type === "hybrid" && (
          <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-300 ring-1 ring-amber-500/30">
            Hybrid
          </span>
        )}
        {job.requires_leetcode && (
          <span className="rounded bg-violet-500/15 px-1.5 py-0.5 text-[10px] font-medium text-violet-300 ring-1 ring-violet-500/30">
            LeetCode
          </span>
        )}
        <span className="font-mono-tabular text-slate-300">{salaryText}</span>
        <span className="text-slate-400">{formatPostedDate(job.posted_at)}</span>
        {job.landing_odds && (
          <span className="text-slate-400">· {job.landing_odds}</span>
        )}
        {(job.tailored_resume_count ?? 0) > 0 && (
          <span
            aria-label={`${job.tailored_resume_count} tailored resumes`}
            className="font-mono-tabular ml-auto inline-flex items-center gap-1 rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-medium text-sky-300 ring-1 ring-sky-500/30"
          >
            <FileText className="h-2.5 w-2.5" />
            {job.tailored_resume_count}
          </span>
        )}
      </div>
    </button>
  );
}
