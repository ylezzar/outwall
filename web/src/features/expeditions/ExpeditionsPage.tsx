import {
  Activity,
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Layers,
  Play,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { useMemo, useState } from "react";
import { ApiError } from "../../api/client";
import {
  useCheckCompanies,
  useCompanies,
  useExpeditions,
  useJobs,
  useScoreAllPending,
  useScoreExpedition,
  useScoringQueue,
  useTriggerExpedition,
  useUpdateCompany,
} from "../../api/queries";
import type {
  CompanyCheckItem,
  ExpeditionResponse,
  ExpeditionScoreResponse,
  ScorerProviderName,
} from "../../api/types";
import { ScoringQueueBanner } from "./ScoringQueueBanner";

const SCORER_PROVIDERS: Array<{ value: ScorerProviderName; label: string }> = [
  { value: "manual_batch", label: "Manual Batch (Export IDs)" },
  { value: "gemini", label: "Gemini" },
  { value: "openai", label: "OpenAI" },
  { value: "anthropic", label: "Anthropic" },
  { value: "ollama", label: "Ollama (Local)" },
];

export function ExpeditionsPage() {
  const [scopeMode, setScopeMode] = useState<"all" | "selected">("all");
  const [selectedCompanyIds, setSelectedCompanyIds] = useState<string[]>([]);
  const [maxBatch, setMaxBatch] = useState(50);
  const [activeExpeditionId, setActiveExpeditionId] = useState<string | null>(
    null,
  );
  const [scorerProvider, setScorerProvider] =
    useState<ScorerProviderName>("gemini");
  const [lastScoreResult, setLastScoreResult] =
    useState<ExpeditionScoreResponse | null>(null);
  const [healthMap, setHealthMap] = useState<Record<string, CompanyCheckItem>>(
    {},
  );
  const [expandedRunErrors, setExpandedRunErrors] = useState<
    Record<string, boolean>
  >({});
  const [scoreAllNotice, setScoreAllNotice] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const companiesQuery = useCompanies();
  const expeditionsQuery = useExpeditions(20);
  const pendingJobsQuery = useJobs({ triage_status: "pending_flare", limit: 1 });
  const scoringQueueQuery = useScoringQueue();
  const triggerMutation = useTriggerExpedition();
  const scoreMutation = useScoreExpedition();
  const scoreAllMutation = useScoreAllPending();
  const checkMutation = useCheckCompanies();
  const updateCompanyMutation = useUpdateCompany();

  const pendingToScore = pendingJobsQuery.data?.total;

  const companies = useMemo(() => companiesQuery.data ?? [], [companiesQuery.data]);
  const expeditions = useMemo(
    () => expeditionsQuery.data ?? [],
    [expeditionsQuery.data],
  );

  const activeExpedition: ExpeditionResponse | undefined = useMemo(() => {
    if (activeExpeditionId) {
      return expeditions.find((e) => e.id === activeExpeditionId) ?? expeditions[0];
    }
    return expeditions[0];
  }, [activeExpeditionId, expeditions]);

  const toggleCompanySelection = (id: string) => {
    setSelectedCompanyIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  };

  const handleLaunch = async () => {
    setErrorBanner(null);
    setLastScoreResult(null);
    const companyIds =
      scopeMode === "selected" && selectedCompanyIds.length > 0
        ? selectedCompanyIds
        : null;
    try {
      const created = await triggerMutation.mutateAsync({
        company_ids: companyIds,
        max_batch: Math.max(1, Math.min(500, maxBatch || 50)),
        auto_score: true,
      });
      setActiveExpeditionId(created.id);
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.detail : "Failed to launch expedition.",
      );
    }
  };

  const handleScorePending = async () => {
    if (!activeExpedition) return;
    setErrorBanner(null);
    try {
      const result = await scoreMutation.mutateAsync({
        expeditionId: activeExpedition.id,
        payload: {
          provider: scorerProvider,
          max_jobs: 25,
        },
      });
      setLastScoreResult(result);
      const errEntries = Object.entries(result.errors ?? {});
      if (result.failed > 0 || errEntries.length > 0) {
        const firstDetail = errEntries[0]?.[1];
        setErrorBanner(
          `Scoring completed with errors (${result.failed}/${result.attempted} failed)${firstDetail ? `: ${firstDetail}` : "."}`,
        );
      }
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.detail : "Failed to score pending flares.",
      );
    }
  };

  const handleScoreAllPending = async () => {
    setErrorBanner(null);
    setScoreAllNotice(null);
    try {
      const res = await scoreAllMutation.mutateAsync();
      setScoreAllNotice(
        `Queued ${res.enqueued_count} newly added (${res.total_pending_backlog} total pending backlog).`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.detail : "Failed to enqueue pending backlog.",
      );
    }
  };

  const handleCheckSources = async (companyIds?: string[]) => {
    setErrorBanner(null);
    try {
      const res = await checkMutation.mutateAsync(
        companyIds ? { company_ids: companyIds } : {},
      );
      setHealthMap((prev) => {
        const next = { ...prev };
        for (const item of res.results) {
          next[item.company_id] = item;
        }
        return next;
      });
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.detail : "Source health check failed.",
      );
    }
  };

  const handleToggleCompany = async (companyId: string, enabled: boolean) => {
    setErrorBanner(null);
    try {
      await updateCompanyMutation.mutateAsync({
        companyId,
        payload: { enabled },
      });
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.detail : "Failed to update company.",
      );
    }
  };

  const scoringSummary = activeExpedition?.scoring as
    | {
        green?: number;
        amber?: number;
        red?: number;
        failed?: number;
        errors?: Record<string, string>;
      }
    | null
    | undefined;

  const activeScoringErrors: Array<[string, string]> = useMemo(() => {
    if (
      lastScoreResult &&
      activeExpedition &&
      lastScoreResult.expedition_id === activeExpedition.id &&
      Object.keys(lastScoreResult.errors ?? {}).length > 0
    ) {
      return Object.entries(lastScoreResult.errors ?? {});
    }
    return Object.entries(scoringSummary?.errors ?? {});
  }, [lastScoreResult, activeExpedition, scoringSummary]);

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-5 lg:p-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-100">
            Expeditions & Sources
          </h1>
          <p className="mt-0.5 text-sm text-slate-400">
            Fetch public ATS postings, inspect Stage-2 funnel telemetry, and score pending flares.
          </p>
        </div>
      </div>

      {errorBanner && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/40 bg-rose-950/50 px-4 py-3 text-sm text-rose-200"
        >
          {errorBanner}
        </div>
      )}

      {scoringQueueQuery.data && (
        <ScoringQueueBanner queue={scoringQueueQuery.data} />
      )}

      {/* Launch + Live Funnel Telemetry */}
      <div className="grid gap-5 lg:grid-cols-5">
        {/* Launch Control */}
        <section className="space-y-4 rounded-xl border border-slate-800 bg-[#0f172a] p-5 lg:col-span-2">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-100">
              Launch Expedition
            </h2>
            <span className="text-xs text-slate-400">Stage 1 & 2</span>
          </div>

          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setScopeMode("all")}
              className={`flex-1 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                scopeMode === "all"
                  ? "bg-slate-800 text-slate-100 ring-1 ring-slate-600"
                  : "border border-slate-800 bg-[#090d16] text-slate-400"
              }`}
            >
              All Enabled
            </button>
            <button
              type="button"
              onClick={() => setScopeMode("selected")}
              className={`flex-1 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                scopeMode === "selected"
                  ? "bg-slate-800 text-slate-100 ring-1 ring-slate-600"
                  : "border border-slate-800 bg-[#090d16] text-slate-400"
              }`}
            >
              Selected ({selectedCompanyIds.length})
            </button>
          </div>

          {scopeMode === "selected" && (
            <div className="flex flex-wrap gap-1.5">
              {companies.map((company) => {
                const picked = selectedCompanyIds.includes(company.id);
                return (
                  <button
                    key={company.id}
                    type="button"
                    aria-pressed={picked}
                    onClick={() => toggleCompanySelection(company.id)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                      picked
                        ? "bg-emerald-500/20 text-emerald-200 ring-1 ring-emerald-500/40"
                        : "border border-slate-800 bg-[#090d16] text-slate-300 hover:border-slate-700"
                    }`}
                  >
                    {company.name}
                  </button>
                );
              })}
            </div>
          )}

          <div>
            <label
              htmlFor="expedition-max-batch"
              className="block text-xs font-medium text-slate-300"
            >
              Max Batch Size
            </label>
            <input
              id="expedition-max-batch"
              type="number"
              min={1}
              max={500}
              value={maxBatch}
              onChange={(e) => setMaxBatch(Number(e.target.value))}
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <button
            type="button"
            disabled={
              triggerMutation.isPending ||
              (scopeMode === "selected" && selectedCompanyIds.length === 0)
            }
            onClick={() => void handleLaunch()}
            className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Play className="h-4 w-4" />
            {triggerMutation.isPending ? "Running Expedition..." : "Launch Expedition"}
          </button>
        </section>

        {/* Funnel Telemetry Card */}
        <section
          aria-label="Funnel Telemetry"
          className="space-y-4 rounded-xl border border-slate-800 bg-[#0f172a] p-5 lg:col-span-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Funnel Telemetry
              </h2>
              <p className="text-xs text-slate-400">
                {activeExpedition
                  ? `Run ${activeExpedition.id} · ${activeExpedition.status}`
                  : "No expedition selected"}
              </p>
            </div>
            {activeExpedition && (
              <span className="font-mono-tabular rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-xs text-slate-300">
                {activeExpedition.company_ids.join(", ")}
              </span>
            )}
          </div>

          {activeExpedition ? (
            <>
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
                {[
                  { label: "Fetched", value: activeExpedition.raw_fetched },
                  { label: "Unseen", value: activeExpedition.new_unseen },
                  {
                    label: "Territory",
                    value: activeExpedition.territory_matched,
                  },
                  {
                    label: "Pre-Filtered",
                    value: activeExpedition.passed_pre_filter,
                  },
                  {
                    label: "Flares",
                    value: activeExpedition.ready_for_flare,
                    accent: "text-emerald-400",
                  },
                ].map((stage) => (
                  <div
                    key={stage.label}
                    className="rounded-lg border border-slate-800 bg-[#090d16] p-3"
                  >
                    <div className="text-[11px] font-medium text-slate-400">
                      {stage.label}
                    </div>
                    <div
                      className={`font-mono-tabular mt-1 text-xl font-semibold ${
                        stage.accent ?? "text-slate-100"
                      }`}
                    >
                      {stage.value}
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800/80 bg-[#090d16] px-3.5 py-2.5 text-xs">
                <div className="flex flex-wrap items-center gap-4">
                  <span className="text-slate-400">
                    Salary Rejected:{" "}
                    <strong className="font-mono-tabular text-rose-300">
                      {activeExpedition.salary_rejected}
                    </strong>
                  </span>
                  {typeof pendingToScore === "number" && (
                    <span className="text-slate-400">
                      Pending to Score:{" "}
                      <strong className="font-mono-tabular text-amber-300">
                        {pendingToScore}
                      </strong>
                    </span>
                  )}
                  {(activeExpedition.queued_for_scoring ?? 0) > 0 && (
                    <span className="text-slate-400">
                      Queued by Run:{" "}
                      <strong className="font-mono-tabular text-emerald-300">
                        {activeExpedition.queued_for_scoring}
                      </strong>
                    </span>
                  )}
                </div>
                {scoringSummary && (
                  <div className="font-mono-tabular flex flex-wrap items-center gap-3">
                    <span className="text-slate-500">Last batch:</span>
                    <span className="text-emerald-400">
                      Green {String(scoringSummary.green ?? 0)}
                    </span>
                    <span className="text-amber-400">
                      Amber {String(scoringSummary.amber ?? 0)}
                    </span>
                    <span className="text-rose-400">
                      Red {String(scoringSummary.red ?? 0)}
                    </span>
                    {Number(scoringSummary.failed ?? 0) > 0 && (
                      <span className="text-rose-300">
                        Failed {String(scoringSummary.failed)}
                      </span>
                    )}
                  </div>
                )}
              </div>

              {activeScoringErrors.length > 0 && (
                <div
                  role="alert"
                  className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3.5 py-2.5 text-xs text-rose-200"
                >
                  <div className="font-semibold text-rose-100">
                    Scoring errors
                  </div>
                  <ul className="mt-1 space-y-0.5">
                    {activeScoringErrors.map(([chunkKey, msg]) => (
                      <li key={chunkKey}>
                        <strong className="font-mono-tabular">
                          {chunkKey}:
                        </strong>{" "}
                        {msg}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Score Pending Flares Control */}
              <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3">
                <select
                  aria-label="Scoring provider"
                  value={scorerProvider}
                  onChange={(e) =>
                    setScorerProvider(e.target.value as ScorerProviderName)
                  }
                  className="rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-200 focus:border-emerald-500/60 focus:outline-none"
                >
                  {SCORER_PROVIDERS.map((p) => (
                    <option key={p.value} value={p.value}>
                      {p.label}
                    </option>
                  ))}
                </select>

                <button
                  type="button"
                  disabled={scoreMutation.isPending || pendingToScore === 0}
                  onClick={() => void handleScorePending()}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/25 disabled:opacity-50"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  {scoreMutation.isPending
                    ? "Scoring..."
                    : "Score Pending Flares"}
                </button>

                <button
                  type="button"
                  disabled={scoreAllMutation.isPending || pendingToScore === 0}
                  onClick={() => void handleScoreAllPending()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
                >
                  <Layers className="h-3.5 w-3.5" />
                  {scoreAllMutation.isPending ? "Queueing..." : "Score All Pending"}
                </button>

                {scoreAllNotice && (
                  <span className="font-mono-tabular text-xs text-emerald-300">
                    {scoreAllNotice}
                  </span>
                )}

                {lastScoreResult && (
                  <span
                    className={`font-mono-tabular text-xs ${
                      lastScoreResult.failed > 0
                        ? "text-rose-300"
                        : "text-slate-300"
                    }`}
                  >
                    {lastScoreResult.status === "awaiting_manual_scores"
                      ? `Awaiting manual scores (${lastScoreResult.pending_job_ids?.length ?? 0} pending)`
                      : `Scored ${lastScoreResult.scored}: ${lastScoreResult.green}G / ${lastScoreResult.amber}A / ${lastScoreResult.red}R (${lastScoreResult.hard_rule_overrides} overrides${lastScoreResult.failed > 0 ? `, ${lastScoreResult.failed} failed` : ""})`}
                  </span>
                )}
              </div>
            </>
          ) : (
            <p className="text-sm text-slate-400">
              Launch an expedition to view Stage-2 funnel telemetry.
            </p>
          )}
        </section>
      </div>

      {/* Run History */}
      <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-5">
        <h2 className="mb-3 text-sm font-semibold text-slate-100">
          Run History
        </h2>
        {expeditions.length === 0 ? (
          <p className="text-xs text-slate-400">No expedition runs recorded yet.</p>
        ) : (
          <div className="divide-y divide-slate-800/80">
            {expeditions.map((exp) => {
              const expScoring = exp.scoring as
                | { errors?: Record<string, string> }
                | null
                | undefined;
              const scoringErrs = Object.entries(expScoring?.errors ?? {}).map(
                ([k, v]): [string, string] => [`scoring/${k}`, v],
              );
              const errorEntries: Array<[string, string]> = [
                ...Object.entries(exp.errors ?? {}),
                ...scoringErrs,
              ];
              const expanded = Boolean(expandedRunErrors[exp.id]);
              return (
                <div key={exp.id} className="py-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => setActiveExpeditionId(exp.id)}
                      className="text-left hover:underline"
                    >
                      <span className="font-mono-tabular text-xs font-semibold text-slate-200">
                        {exp.id}
                      </span>
                      <span className="ml-2 text-xs text-slate-400">
                        {exp.company_ids.join(", ")}
                      </span>
                    </button>

                    <div className="flex items-center gap-3 text-xs">
                      <span className="font-mono-tabular text-slate-300">
                        {exp.raw_fetched} → {exp.ready_for_flare} flares
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          errorEntries.length > 0
                            ? "bg-amber-500/15 text-amber-300"
                            : "bg-emerald-500/15 text-emerald-300"
                        }`}
                      >
                        {exp.status}
                      </span>
                      {errorEntries.length > 0 && (
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedRunErrors((prev) => ({
                              ...prev,
                              [exp.id]: !expanded,
                            }))
                          }
                          className="inline-flex items-center gap-1 text-rose-300 hover:text-rose-200"
                        >
                          {expanded ? (
                            <ChevronDown className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5" />
                          )}
                          {errorEntries.length} error
                          {errorEntries.length > 1 ? "s" : ""}
                        </button>
                      )}
                    </div>
                  </div>

                  {expanded && errorEntries.length > 0 && (
                    <ul className="mt-2 space-y-1 rounded-lg border border-rose-500/30 bg-rose-950/30 p-3 text-xs text-rose-200">
                      {errorEntries.map(([cid, msg]) => (
                        <li key={cid}>
                          <strong className="font-mono-tabular">{cid}:</strong>{" "}
                          {msg}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Company Source Health Checks */}
      <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              Company ATS Sources
            </h2>
            <p className="text-xs text-slate-400">
              Verify live public ATS endpoint health and toggle tracked portals.
            </p>
          </div>
          <button
            type="button"
            disabled={checkMutation.isPending}
            onClick={() => void handleCheckSources()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-slate-700 disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${
                checkMutation.isPending ? "animate-spin" : ""
              }`}
            />
            {checkMutation.isPending ? "Checking..." : "Check Sources"}
          </button>
        </div>

        <div className="divide-y divide-slate-800/80">
          {companies.map((company) => {
            const check = healthMap[company.id];
            return (
              <div
                key={company.id}
                className="flex flex-wrap items-center justify-between gap-3 py-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium text-slate-100">
                      {company.name}
                    </span>
                    <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[11px] text-slate-400 ring-1 ring-slate-800">
                      {company.connector_type}
                    </span>
                    {check ? (
                      check.ok ? (
                        <span className="inline-flex items-center gap-1 text-xs text-emerald-400">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          OK ({check.sample_count} samples)
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-xs text-rose-400">
                          <AlertCircle className="h-3.5 w-3.5" />
                          {check.error ?? "Failed"}
                        </span>
                      )
                    ) : company.last_error ? (
                      <span className="inline-flex items-center gap-1 text-xs text-amber-300">
                        <Activity className="h-3.5 w-3.5" />
                        {company.last_error}
                      </span>
                    ) : null}
                  </div>
                  {check?.note && (
                    <p className="mt-0.5 text-xs text-slate-400">{check.note}</p>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={checkMutation.isPending}
                    onClick={() => void handleCheckSources([company.id])}
                    className="rounded-md border border-slate-800 bg-[#090d16] px-2.5 py-1 text-xs text-slate-300 hover:border-slate-700"
                  >
                    Check
                  </button>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={company.enabled}
                    aria-label={`Toggle ${company.name}`}
                    disabled={updateCompanyMutation.isPending}
                    onClick={() =>
                      void handleToggleCompany(company.id, !company.enabled)
                    }
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                      company.enabled
                        ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/35"
                        : "bg-slate-800 text-slate-400 ring-1 ring-slate-700"
                    }`}
                  >
                    {company.enabled ? "Enabled" : "Disabled"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
