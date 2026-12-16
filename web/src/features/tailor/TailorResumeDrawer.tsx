import { FileText, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import {
  useConfirmTailorSession,
  useCreateTailorSession,
  useJobTailorSessions,
  useUpdateJobStatus,
} from "../../api/queries";
import type {
  JobDetailResponse,
  ScorerProviderName,
  TailorGapAnswerInput,
  TailorSessionResponse,
} from "../../api/types";
import { GeneratingStep } from "./GeneratingStep";
import { ReviewApplyStep } from "./ReviewApplyStep";
import { SkillCheckStep } from "./SkillCheckStep";

type DrawerStep = "skill_check" | "generating" | "review_apply";
type AutomatedProvider = Exclude<ScorerProviderName, "manual_batch">;

interface TailorResumeDrawerProps {
  job: JobDetailResponse | null;
  onClose: () => void;
}

export function TailorResumeDrawer({ job, onClose }: TailorResumeDrawerProps) {
  const jobId = job?.id ?? null;
  const sessionsQuery = useJobTailorSessions(jobId, Boolean(job));
  const createMutation = useCreateTailorSession();
  const confirmMutation = useConfirmTailorSession();
  const updateStatusMutation = useUpdateJobStatus();

  const [step, setStep] = useState<DrawerStep>("generating");
  const [activeSession, setActiveSession] =
    useState<TailorSessionResponse | null>(null);
  const [lastAnswers, setLastAnswers] = useState<TailorGapAnswerInput[]>([]);
  const [selectedProvider, setSelectedProvider] =
    useState<AutomatedProvider>("gemini");
  const [needsProviderPick, setNeedsProviderPick] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [applyError, setApplyError] = useState<string | null>(null);
  const autoStartedJobRef = useRef<string | null>(null);

  const completedVersions = useMemo(
    () =>
      (sessionsQuery.data ?? []).filter(
        (s) => s.status === "completed" && s.pdf_ready,
      ),
    [sessionsQuery.data],
  );

  const startNewSession = useCallback(
    async (targetJobId: string, provider?: AutomatedProvider) => {
      setErrorMessage(null);
      setNeedsProviderPick(false);
      setStep("generating");
      try {
        const session = await createMutation.mutateAsync({
          jobId: targetJobId,
          payload: provider ? { provider } : {},
        });
        setActiveSession(session);
        if (session.status === "awaiting_gap_answers") {
          setStep("skill_check");
        } else if (session.status === "completed") {
          setStep("review_apply");
        } else {
          setErrorMessage(
            session.error_message ?? "Failed to draft or compile resume.",
          );
          setStep("generating");
        }
      } catch (err) {
        const detail =
          err instanceof ApiError
            ? err.detail
            : "Failed to start resume tailoring.";
        if (detail.includes("manual_batch")) {
          setNeedsProviderPick(true);
        }
        setErrorMessage(detail);
        setStep("generating");
      }
    },
    [createMutation],
  );

  useEffect(() => {
    if (!job) {
      autoStartedJobRef.current = null;
      setActiveSession(null);
      setErrorMessage(null);
      setApplyError(null);
      setNeedsProviderPick(false);
      return;
    }
    if (!sessionsQuery.isSuccess) return;
    if (autoStartedJobRef.current === job.id) return;

    autoStartedJobRef.current = job.id;
    const existingCompleted = (sessionsQuery.data ?? []).filter(
      (s) => s.status === "completed" && s.pdf_ready,
    );
    if (existingCompleted.length > 0) {
      setActiveSession(existingCompleted[0]);
      setStep("review_apply");
      return;
    }
    const pending = (sessionsQuery.data ?? []).find(
      (s) => s.status === "awaiting_gap_answers",
    );
    if (pending) {
      setActiveSession(pending);
      setStep("skill_check");
      return;
    }
    void startNewSession(job.id);
  }, [job, sessionsQuery.isSuccess, sessionsQuery.data, startNewSession]);

  useEffect(() => {
    if (!job) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [job, onClose]);

  if (!job) return null;

  const submitGapAnswers = async (answers: TailorGapAnswerInput[]) => {
    if (!activeSession) return;
    setLastAnswers(answers);
    setErrorMessage(null);
    setStep("generating");
    try {
      const updated = await confirmMutation.mutateAsync({
        sessionId: activeSession.id,
        jobId: job.id,
        payload: { answers },
      });
      setActiveSession(updated);
      if (updated.status === "completed") {
        setStep("review_apply");
      } else {
        setErrorMessage(
          updated.error_message ?? "Failed to compile 1-page Typst PDF.",
        );
        setStep("generating");
      }
    } catch (err) {
      const detail =
        err instanceof ApiError
          ? err.detail
          : "Failed to generate tailored resume.";
      setErrorMessage(detail);
      setStep("generating");
    }
  };

  const handleMarkApplied = async (sessionId: string) => {
    setApplyError(null);
    try {
      await updateStatusMutation.mutateAsync({
        jobId: job.id,
        payload: {
          triage_status: "applied",
          applied_tailor_session_id: sessionId,
        },
      });
    } catch (err) {
      setApplyError(
        err instanceof ApiError
          ? err.detail
          : "Failed to mark job applied with tailored resume.",
      );
    }
  };

  const stepItems: Array<{ id: DrawerStep; label: string }> = [
    { id: "skill_check", label: "1. Skill Check" },
    { id: "generating", label: "2. Generating" },
    { id: "review_apply", label: "3. Review & Apply" },
  ];

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-950/75 backdrop-blur-xs">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="tailor-studio-title"
        className="flex h-full w-full max-w-3xl flex-col border-l border-slate-800 bg-[#0b1120] shadow-2xl"
      >
        {/* Header */}
        <div className="border-b border-slate-800 bg-[#0c1322] px-5 py-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-sky-400">
                <FileText className="h-3.5 w-3.5" />
                Resume Tailoring Studio
              </div>
              <h2
                id="tailor-studio-title"
                className="mt-1 text-base font-semibold text-slate-50"
              >
                {job.title}
              </h2>
            </div>
            <button
              type="button"
              aria-label="Close Tailoring Studio"
              onClick={onClose}
              className="rounded-lg border border-slate-700 bg-slate-900 p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="mt-3 flex flex-wrap gap-2">
            {stepItems.map((item) => {
              const active = item.id === step;
              return (
                <span
                  key={item.id}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                    active
                      ? "bg-sky-500/20 text-sky-200 ring-1 ring-sky-500/40"
                      : "bg-slate-900 text-slate-400"
                  }`}
                >
                  {item.label}
                </span>
              );
            })}
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5">
          {sessionsQuery.isLoading && !activeSession ? (
            <GeneratingStep title="Checking tailoring history..." />
          ) : needsProviderPick ? (
            <div className="space-y-4 rounded-xl border border-slate-800 bg-[#0f172a] p-5">
              <p className="text-sm font-medium text-slate-100">
                Select an automated LLM provider for Resume Tailoring
              </p>
              <p className="text-xs text-slate-400">
                {errorMessage ??
                  "Default scorer is set to manual_batch. Pick an active LLM provider configured in .env."}
              </p>
              <div className="flex flex-wrap items-center gap-3">
                <select
                  aria-label="Tailoring LLM Provider"
                  value={selectedProvider}
                  onChange={(e) =>
                    setSelectedProvider(e.target.value as AutomatedProvider)
                  }
                  className="rounded-lg border border-slate-700 bg-[#090d16] px-3 py-1.5 text-xs text-slate-100"
                >
                  <option value="gemini">Gemini</option>
                  <option value="openai">OpenAI</option>
                  <option value="anthropic">Anthropic</option>
                  <option value="ollama">Ollama (Local)</option>
                </select>
                <button
                  type="button"
                  onClick={() => void startNewSession(job.id, selectedProvider)}
                  className="rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
                >
                  Start Skill Check
                </button>
              </div>
            </div>
          ) : step === "skill_check" && activeSession ? (
            <SkillCheckStep
              key={activeSession.id}
              questions={activeSession.gap_questions ?? []}
              isSubmitting={confirmMutation.isPending}
              errorMessage={errorMessage}
              onSubmit={(answers) => void submitGapAnswers(answers)}
            />
          ) : step === "review_apply" && activeSession ? (
            <ReviewApplyStep
              job={job}
              session={activeSession}
              versions={
                completedVersions.some((v) => v.id === activeSession.id)
                  ? completedVersions
                  : [activeSession, ...completedVersions]
              }
              isMarkingApplied={updateStatusMutation.isPending}
              applyError={applyError}
              onSelectVersion={(sid) => {
                const match = completedVersions.find((v) => v.id === sid);
                if (match) setActiveSession(match);
              }}
              onStartNewVersion={() => void startNewSession(job.id)}
              onMarkApplied={(sid) => void handleMarkApplied(sid)}
            />
          ) : (
            <GeneratingStep
              title={
                activeSession?.status === "awaiting_gap_answers" ||
                lastAnswers.length > 0
                  ? "Drafting tailored 1-page resume & compiling Typst PDF..."
                  : "Analyzing job description against your Dossier..."
              }
              errorMessage={errorMessage}
              onRetry={() => {
                if (
                  activeSession &&
                  (activeSession.gap_questions?.length ?? 0) > 0 &&
                  lastAnswers.length > 0
                ) {
                  void submitGapAnswers(lastAnswers);
                } else {
                  void startNewSession(job.id);
                }
              }}
              onBack={
                activeSession && (activeSession.gap_questions?.length ?? 0) > 0
                  ? () => {
                      setErrorMessage(null);
                      setStep("skill_check");
                    }
                  : undefined
              }
            />
          )}
        </div>
      </div>
    </div>
  );
}
