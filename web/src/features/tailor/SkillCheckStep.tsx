import { useState } from "react";
import type {
  GapDisposition,
  TailorGapAnswerInput,
  TailorGapQuestion,
} from "../../api/types";

interface DraftAnswer {
  status: GapDisposition | null;
  userContext: string;
  saveToDossier: boolean;
  rememberNonExperience: boolean;
}

interface SkillCheckStepProps {
  questions: TailorGapQuestion[];
  isSubmitting: boolean;
  errorMessage?: string | null;
  onSubmit: (answers: TailorGapAnswerInput[]) => void;
}

export function SkillCheckStep({
  questions,
  isSubmitting,
  errorMessage,
  onSubmit,
}: SkillCheckStepProps) {
  const [drafts, setDrafts] = useState<Record<string, DraftAnswer>>(() => {
    const initial: Record<string, DraftAnswer> = {};
    for (const q of questions) {
      initial[q.id] = {
        status: null,
        userContext: "",
        saveToDossier: true,
        rememberNonExperience: true,
      };
    }
    return initial;
  });

  const updateDraft = (questionId: string, patch: Partial<DraftAnswer>) => {
    setDrafts((prev) => ({
      ...prev,
      [questionId]: {
        ...(prev[questionId] ?? {
          status: null,
          userContext: "",
          saveToDossier: true,
          rememberNonExperience: true,
        }),
        ...patch,
      },
    }));
  };

  const allAnswered = questions.every((q) => drafts[q.id]?.status !== null);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!allAnswered || isSubmitting) return;
    const answers: TailorGapAnswerInput[] = questions.map((q) => {
      const draft = drafts[q.id];
      return {
        question_id: q.id,
        status: draft.status!,
        user_context:
          draft.status === "none" ? null : draft.userContext.trim() || null,
        save_to_dossier:
          draft.status === "confirmed" ? draft.saveToDossier : false,
        remember_non_experience:
          draft.status === "none" ? draft.rememberNonExperience : false,
      };
    });
    onSubmit(answers);
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="rounded-xl border border-slate-800 bg-[#0f172a] p-4">
        <p className="text-xs font-medium text-slate-200">
          Confirm up to {questions.length}{" "}
          {questions.length === 1 ? "skill gap" : "skill gaps"} from this job
          description before drafting your 1-page resume.
        </p>
        <p className="mt-1 text-xs text-slate-400">
          Outwall never invents metrics or claims skills marked Adjacent or No.
        </p>
      </div>

      {errorMessage && (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-200"
        >
          {errorMessage}
        </div>
      )}

      <div className="space-y-3">
        {questions.map((q, index) => {
          const draft = drafts[q.id] ?? {
            status: null,
            userContext: "",
            saveToDossier: true,
            rememberNonExperience: true,
          };

          return (
            <section
              key={q.id}
              aria-label={`Skill check: ${q.skill}`}
              className="rounded-xl border border-slate-800 bg-[#0f172a] p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-mono-tabular text-xs text-slate-500">
                    {index + 1}/{questions.length}
                  </span>
                  <h3 className="text-sm font-semibold text-slate-100">
                    {q.skill}
                  </h3>
                </div>
                <span className="rounded-full border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-slate-300">
                  {q.importance} impact
                </span>
              </div>

              <p className="mt-1.5 text-xs text-slate-400">{q.jd_context}</p>
              <p className="mt-1 text-sm text-slate-200">{q.question}</p>

              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => updateDraft(q.id, { status: "confirmed" })}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    draft.status === "confirmed"
                      ? "bg-emerald-500/20 text-emerald-200 ring-1 ring-emerald-500/50"
                      : "border border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  Yes, I have this
                </button>
                <button
                  type="button"
                  onClick={() => updateDraft(q.id, { status: "adjacent" })}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    draft.status === "adjacent"
                      ? "bg-amber-500/20 text-amber-200 ring-1 ring-amber-500/50"
                      : "border border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  Adjacent (Prep only)
                </button>
                <button
                  type="button"
                  onClick={() => updateDraft(q.id, { status: "none" })}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    draft.status === "none"
                      ? "bg-rose-500/20 text-rose-200 ring-1 ring-rose-500/50"
                      : "border border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  No
                </button>
              </div>

              {draft.status === "confirmed" && (
                <div className="mt-3 space-y-2 border-t border-slate-800/80 pt-3">
                  <input
                    type="text"
                    aria-label={`${q.skill} 1-line detail`}
                    value={draft.userContext}
                    onChange={(e) =>
                      updateDraft(q.id, { userContext: e.target.value })
                    }
                    placeholder="Optional 1-line detail (only verified facts you want cited)"
                    className="w-full rounded-lg border border-slate-700 bg-[#090d16] px-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-emerald-500/60 focus:outline-none"
                  />
                  <label className="inline-flex items-center gap-2 text-xs text-slate-300">
                    <input
                      type="checkbox"
                      checked={draft.saveToDossier}
                      onChange={(e) =>
                        updateDraft(q.id, { saveToDossier: e.target.checked })
                      }
                      className="rounded border-slate-600 bg-slate-900 text-emerald-500"
                    />
                    Save to Dossier
                  </label>
                </div>
              )}

              {draft.status === "adjacent" && (
                <div className="mt-3 border-t border-slate-800/80 pt-3">
                  <input
                    type="text"
                    aria-label={`${q.skill} interview prep note`}
                    value={draft.userContext}
                    onChange={(e) =>
                      updateDraft(q.id, { userContext: e.target.value })
                    }
                    placeholder="Optional bridge note for interview prep only (never put on PDF)"
                    className="w-full rounded-lg border border-slate-700 bg-[#090d16] px-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-amber-500/60 focus:outline-none"
                  />
                </div>
              )}

              {draft.status === "none" && (
                <div className="mt-3 border-t border-slate-800/80 pt-3">
                  <label className="inline-flex items-center gap-2 text-xs text-slate-300">
                    <input
                      type="checkbox"
                      checked={draft.rememberNonExperience}
                      onChange={(e) =>
                        updateDraft(q.id, {
                          rememberNonExperience: e.target.checked,
                        })
                      }
                      className="rounded border-slate-600 bg-slate-900 text-rose-500"
                    />
                    Don&apos;t ask again (add to Dossier non-experience guardrails)
                  </label>
                </div>
              )}
            </section>
          );
        })}
      </div>

      <div className="flex justify-end border-t border-slate-800 pt-4">
        <button
          type="submit"
          disabled={!allAnswered || isSubmitting}
          className="rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {isSubmitting ? "Generating..." : "Generate 1-Page Resume"}
        </button>
      </div>
    </form>
  );
}
