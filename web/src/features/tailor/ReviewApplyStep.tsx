import {
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  MessageSquareText,
  Plus,
} from "lucide-react";
import { useState } from "react";
import { apiClient } from "../../api/client";
import type { JobDetailResponse, TailorSessionResponse } from "../../api/types";

type ReviewTab = "preview" | "talking_points";

interface ReviewApplyStepProps {
  job: JobDetailResponse;
  session: TailorSessionResponse;
  versions: TailorSessionResponse[];
  isMarkingApplied: boolean;
  applyError?: string | null;
  onSelectVersion: (sessionId: string) => void;
  onStartNewVersion: () => void;
  onMarkApplied: (sessionId: string) => void;
}

export function ReviewApplyStep({
  job,
  session,
  versions,
  isMarkingApplied,
  applyError,
  onSelectVersion,
  onStartNewVersion,
  onMarkApplied,
}: ReviewApplyStepProps) {
  const [activeTab, setActiveTab] = useState<ReviewTab>("preview");

  const previewUrl = apiClient.getTailorPdfUrl(session.id, false);
  const downloadUrl = apiClient.getTailorPdfUrl(session.id, true);
  const filename = session.pdf_filename ?? "Candidate_Resume.pdf";
  const isAppliedWithThis =
    job.triage_status === "applied" &&
    job.applied_tailor_session_id === session.id;

  const matchedKeywords = session.interview_prep?.matched_keywords ?? [];
  const gapTalkingPoints = session.interview_prep?.gap_talking_points ?? [];

  return (
    <div className="space-y-4">
      {/* Version & Action Toolbar */}
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-[#0f172a] p-3">
        {versions.length > 0 && (
          <label className="inline-flex items-center gap-2 text-xs text-slate-300">
            <span>Version:</span>
            <select
              aria-label="Tailored resume version"
              value={session.id}
              onChange={(e) => onSelectVersion(e.target.value)}
              className="rounded-lg border border-slate-700 bg-[#090d16] px-2.5 py-1 text-xs text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            >
              {versions.map((ver, idx) => (
                <option key={ver.id} value={ver.id}>
                  v{versions.length - idx} · {ver.pdf_filename ?? "Resume.pdf"}
                </option>
              ))}
            </select>
          </label>
        )}

        <button
          type="button"
          onClick={onStartNewVersion}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
        >
          <Plus className="h-3.5 w-3.5" />
          New Tailored Version
        </button>

        <div className="ml-auto flex flex-wrap items-center gap-2">
          <a
            href={downloadUrl}
            download={filename}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-slate-800"
          >
            <Download className="h-3.5 w-3.5" />
            Download {filename}
          </a>

          <button
            type="button"
            disabled={isMarkingApplied}
            onClick={() => onMarkApplied(session.id)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              isAppliedWithThis
                ? "bg-emerald-500/20 text-emerald-200 ring-1 ring-emerald-500/40"
                : "bg-emerald-500 text-slate-950 hover:bg-emerald-400"
            }`}
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            {isAppliedWithThis
              ? "Applied w/ This Resume"
              : isMarkingApplied
                ? "Marking Applied..."
                : "Mark Applied"}
          </button>
        </div>
      </div>

      {applyError && (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-200"
        >
          {applyError}
        </div>
      )}

      {/* Sub-tabs */}
      <div className="flex items-center justify-between border-b border-slate-800 pb-2">
        <div role="tablist" aria-label="Tailored resume review" className="flex gap-2">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "preview"}
            onClick={() => setActiveTab("preview")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
              activeTab === "preview"
                ? "bg-slate-800 text-slate-50 ring-1 ring-slate-700"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <FileText className="h-3.5 w-3.5" />
            1-Page PDF Preview
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "talking_points"}
            onClick={() => setActiveTab("talking_points")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
              activeTab === "talking_points"
                ? "bg-slate-800 text-slate-50 ring-1 ring-slate-700"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <MessageSquareText className="h-3.5 w-3.5" />
            Interview Talking Points
          </button>
        </div>

        <span className="font-mono-tabular rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
          {session.page_count ?? 1} Page · Typst
        </span>
      </div>

      {activeTab === "preview" ? (
        <div className="space-y-2">
          {session.pdf_ready ? (
            <iframe
              title="Tailored 1-Page Resume Preview"
              src={previewUrl}
              className="h-[520px] w-full rounded-xl border border-slate-800 bg-white"
            />
          ) : (
            <div className="rounded-xl border border-amber-500/30 bg-amber-950/25 p-4 text-xs text-amber-200">
              PDF preview unavailable for this session state ({session.status}).
            </div>
          )}
          <div className="flex justify-end">
            <a
              href={previewUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-slate-200"
            >
              Open PDF in new tab
              <ExternalLink className="h-3 w-3" />
            </a>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-emerald-400">
              Matched Keywords
            </h3>
            {matchedKeywords.length > 0 ? (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {matchedKeywords.map((kw) => (
                  <span
                    key={kw}
                    className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-xs text-emerald-200"
                  >
                    {kw}
                  </span>
                ))}
              </div>
            ) : (
              <p className="mt-1.5 text-xs text-slate-400">
                No matched keywords recorded.
              </p>
            )}
          </section>

          <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-amber-400">
              Gap Talking Points
            </h3>
            {gapTalkingPoints.length > 0 ? (
              <div className="mt-2 space-y-2.5">
                {gapTalkingPoints.map((tp, idx) => (
                  <div
                    key={`${tp.skill}-${idx}`}
                    className="rounded-lg border border-slate-800 bg-[#090d16] p-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-100">
                        {tp.skill}
                      </span>
                      <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium uppercase text-amber-300">
                        {tp.disposition}
                      </span>
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-slate-300">
                      {tp.talking_point}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-1.5 text-xs text-slate-400">
                No adjacent or unaddressed gaps flagged for interview prep.
              </p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
