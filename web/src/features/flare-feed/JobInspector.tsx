import {
  AlertTriangle,
  Bookmark,
  CheckCircle2,
  ChevronLeft,
  ExternalLink,
  FileText,
  Sparkles,
  Target,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import type { JobDetailResponse, ManualTriageStatus } from "../../api/types";
import { FlareBadge } from "../../components/FlareBadge";
import { SalaryBadge } from "../../components/SalaryBadge";
import { formatPostedDate } from "../../lib/format";

interface JobInspectorProps {
  job: JobDetailResponse | undefined;
  companyName: string;
  isLoading: boolean;
  isUpdating: boolean;
  onTriage: (jobId: string, status: ManualTriageStatus) => void;
  onSaveNotes: (jobId: string, notes: string) => Promise<void>;
  onTailorResume?: (job: JobDetailResponse) => void;
  onCloseMobile?: () => void;
}

export function JobInspector({
  job,
  companyName,
  isLoading,
  isUpdating,
  onTriage,
  onSaveNotes,
  onTailorResume,
  onCloseMobile,
}: JobInspectorProps) {
  const [notesDraft, setNotesDraft] = useState("");
  const [notesSaving, setNotesSaving] = useState(false);
  const [notesSavedToast, setNotesSavedToast] = useState(false);

  useEffect(() => {
    setNotesDraft(job?.notes ?? "");
    setNotesSavedToast(false);
  }, [job?.id, job?.notes]);

  if (isLoading) {
    return (
      <div className="flex h-full items-center justify-center p-8 text-sm text-slate-400">
        Loading job detail...
      </div>
    );
  }

  if (!job) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-8 text-center">
        <p className="text-sm font-medium text-slate-300">
          Select a role to inspect fit analysis & JD
        </p>
        <p className="mt-1 text-xs text-slate-500">
          Use <kbd className="font-mono-tabular">j</kbd> /{" "}
          <kbd className="font-mono-tabular">k</kbd> to move through the feed.
        </p>
      </div>
    );
  }

  const handleSaveNotes = async () => {
    setNotesSaving(true);
    try {
      await onSaveNotes(job.id, notesDraft);
      setNotesSavedToast(true);
    } finally {
      setNotesSaving(false);
    }
  };

  return (
    <div className="flex h-full flex-col overflow-y-auto bg-[#0b1120]">
      {/* Sticky Header */}
      <div className="sticky top-0 z-10 border-b border-slate-800 bg-[#0c1322]/95 px-5 py-4 backdrop-blur-md">
        {onCloseMobile && (
          <button
            type="button"
            onClick={onCloseMobile}
            className="mb-3 inline-flex items-center gap-1 text-xs font-medium text-slate-300 hover:text-white lg:hidden"
          >
            <ChevronLeft className="h-4 w-4" />
            Back to feed
          </button>
        )}

        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
              <span className="font-semibold text-slate-200">{companyName}</span>
              <span>·</span>
              <span>{job.location_raw}</span>
              {job.team && (
                <>
                  <span>·</span>
                  <span>{job.team}</span>
                </>
              )}
              <span>·</span>
              <span>{formatPostedDate(job.posted_at)}</span>
            </div>
            <h2 className="mt-1 text-lg font-semibold tracking-tight text-slate-50">
              {job.title}
            </h2>
          </div>

          <div className="flex items-center gap-2">
            <FlareBadge flare={job.flare} score={job.ai_score} />
            {job.landing_odds && (
              <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-xs font-medium text-slate-300">
                {job.landing_odds} Odds
              </span>
            )}
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <SalaryBadge
            salaryStatus={job.salary_status}
            salaryMin={job.salary_min}
            salaryMax={job.salary_max}
            salaryCurrency={job.salary_currency}
            salaryRaw={job.salary_raw}
          />
          {job.workplace_type === "remote" && (
            <span className="rounded-md border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-xs font-medium text-sky-300">
              Remote
            </span>
          )}
          {job.workplace_type === "hybrid" && (
            <span className="rounded-md border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-300">
              Hybrid
            </span>
          )}
          {job.requires_leetcode && (
            <span className="rounded-md border border-violet-500/30 bg-violet-500/10 px-2 py-0.5 text-xs font-medium text-violet-300">
              LeetCode
            </span>
          )}
          {typeof job.min_base_floor === "number" && (
            <span className="font-mono-tabular rounded-md border border-slate-800 bg-slate-900/90 px-2 py-0.5 text-xs text-slate-400">
              Floor: ${Math.round(job.min_base_floor / 1000)}k{" "}
              {job.floor_currency ?? ""}
            </span>
          )}
          {job.best_archetype && (
            <span className="inline-flex items-center gap-1 rounded-md border border-slate-800 bg-slate-900/90 px-2 py-0.5 text-xs text-slate-300">
              <Target className="h-3 w-3 text-emerald-400" />
              {job.best_archetype}
            </span>
          )}
          {(job.tailored_resume_count ?? 0) > 0 && (
            <span className="font-mono-tabular inline-flex items-center gap-1 rounded-md border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-xs font-medium text-sky-300">
              <FileText className="h-3 w-3" />
              {job.tailored_resume_count} Tailored
            </span>
          )}
          {job.applied_tailor_session_id && (
            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-300">
              <CheckCircle2 className="h-3 w-3" />
              Applied w/ Tailored
            </span>
          )}
        </div>

        {/* Triage Action Bar */}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={isUpdating}
            onClick={() => onTriage(job.id, "saved")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
              job.triage_status === "saved"
                ? "bg-emerald-500/20 text-emerald-200 ring-1 ring-emerald-500/40"
                : "border border-slate-700 bg-slate-900 text-slate-200 hover:border-slate-600 hover:bg-slate-800"
            }`}
          >
            <Bookmark className="h-3.5 w-3.5" />
            Save
            <kbd className="font-mono-tabular ml-1 text-[10px] opacity-70">s</kbd>
          </button>

          <button
            type="button"
            disabled={isUpdating}
            onClick={() => onTriage(job.id, "applied")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
              job.triage_status === "applied"
                ? "bg-emerald-500/20 text-emerald-200 ring-1 ring-emerald-500/40"
                : "border border-slate-700 bg-slate-900 text-slate-200 hover:border-slate-600 hover:bg-slate-800"
            }`}
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            Mark Applied
            <kbd className="font-mono-tabular ml-1 text-[10px] opacity-70">a</kbd>
          </button>

          <button
            type="button"
            disabled={isUpdating}
            onClick={() => onTriage(job.id, "dismissed")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:border-rose-500/40 hover:bg-rose-950/40 hover:text-rose-200"
          >
            <XCircle className="h-3.5 w-3.5" />
            Dismiss
            <kbd className="font-mono-tabular ml-1 text-[10px] opacity-70">x</kbd>
          </button>

          <button
            type="button"
            onClick={() => onTailorResume?.(job)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-semibold text-sky-200 transition hover:bg-sky-500/25"
          >
            <FileText className="h-3.5 w-3.5" />
            Tailor Resume
            {(job.tailored_resume_count ?? 0) > 0 && (
              <span className="font-mono-tabular rounded-full bg-sky-400/20 px-1.5 py-0.5 text-[10px] text-sky-100">
                {job.tailored_resume_count}
              </span>
            )}
          </button>

          <a
            href={job.url}
            target="_blank"
            rel="noopener noreferrer"
            className="ml-auto inline-flex items-center gap-1.5 rounded-lg bg-slate-100 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-white"
          >
            Open Posting
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </div>
      </div>

      {/* Body */}
      <div className="space-y-5 p-5">
        {job.dealbreakers && job.dealbreakers.length > 0 && (
          <section
            aria-label="Dealbreakers"
            className="rounded-xl border border-rose-500/30 bg-rose-950/25 p-4"
          >
            <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-rose-300">
              <AlertTriangle className="h-4 w-4" />
              Dealbreakers
            </div>
            <ul className="list-disc space-y-1 pl-4 text-sm text-rose-100">
              {job.dealbreakers.map((reason, idx) => (
                <li key={idx}>{reason}</li>
              ))}
            </ul>
          </section>
        )}

        <div className="grid gap-3 md:grid-cols-2">
          <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-emerald-400">
              Why Fit
            </h3>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-200">
              {job.why_fit ?? "Pending AI evaluation."}
            </p>
          </section>

          <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-amber-400">
              Main Gap
            </h3>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-200">
              {job.main_gap ?? "None identified yet."}
            </p>
          </section>
        </div>

        <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-4">
          <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-300">
            <Sparkles className="h-3.5 w-3.5 text-emerald-400" />
            Tailor Angle
          </div>
          <p className="mt-1.5 text-sm leading-relaxed text-slate-200">
            {job.resume_angle ?? "Run Flare scoring to generate a tailoring angle."}
          </p>
        </section>

        {/* Triage Notes */}
        <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-4">
          <div className="mb-2 flex items-center justify-between">
            <label
              htmlFor="inspector-notes"
              className="text-xs font-semibold uppercase tracking-wider text-slate-300"
            >
              Notes
            </label>
            {notesSavedToast && (
              <span className="text-xs text-emerald-400">Saved</span>
            )}
          </div>
          <textarea
            id="inspector-notes"
            rows={3}
            value={notesDraft}
            onChange={(e) => {
              setNotesDraft(e.target.value);
              setNotesSavedToast(false);
            }}
            placeholder="Recruiter contacts, referral notes, or interview prep..."
            className="w-full rounded-lg border border-slate-700/80 bg-[#090d16] px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-emerald-500/60 focus:outline-none"
          />
          <div className="mt-2 flex justify-end">
            <button
              type="button"
              disabled={notesSaving}
              onClick={() => void handleSaveNotes()}
              className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-slate-700 disabled:opacity-50"
            >
              {notesSaving ? "Saving..." : "Save Notes"}
            </button>
          </div>
        </section>

        {/* Full Job Description */}
        <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-4">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Job Description
            </h3>
            {job.matched_keywords && job.matched_keywords.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {job.matched_keywords.map((kw) => (
                  <span
                    key={kw}
                    className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-300"
                  >
                    {kw}
                  </span>
                ))}
              </div>
            )}
          </div>
          <div className="whitespace-pre-wrap text-sm leading-relaxed text-slate-300">
            {job.description_text ?? "No job description body stored."}
          </div>
        </section>
      </div>
    </div>
  );
}
