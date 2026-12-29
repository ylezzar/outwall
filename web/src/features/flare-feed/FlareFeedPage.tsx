import { RotateCcw, Search, XCircle } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  useBulkDismissJobs,
  useCompanies,
  useJobDetail,
  useJobs,
  useTerritories,
  useUpdateJobStatus,
} from "../../api/queries";
import type {
  DismissBulkJobsParams,
  JobDetailResponse,
  ListJobsParams,
  ManualTriageStatus,
  SalaryStatus,
} from "../../api/types";
import { ApiError } from "../../api/client";
import { TailorResumeDrawer } from "../tailor/TailorResumeDrawer";
import { DismissAllDialog } from "./DismissAllDialog";
import { JobInspector } from "./JobInspector";
import { JobListItem } from "./JobListItem";
import { useTriageShortcuts } from "./useTriageShortcuts";

type FeedTabId = "green" | "amber" | "saved" | "applied" | "red";
type TabQuery = Partial<Pick<ListJobsParams, "flare" | "triage_status">>;

const TABS: Array<{
  id: FeedTabId;
  label: string;
  dotClass: string;
  query: TabQuery;
}> = [
  {
    id: "green",
    label: "Green Flares",
    dotClass: "bg-emerald-400",
    query: { flare: "green", triage_status: "scored" },
  },
  {
    id: "amber",
    label: "Amber Flares",
    dotClass: "bg-amber-400",
    query: { flare: "amber", triage_status: "scored" },
  },
  {
    id: "saved",
    label: "Saved",
    dotClass: "bg-sky-400",
    query: { triage_status: "saved" },
  },
  {
    id: "applied",
    label: "Applied",
    dotClass: "bg-indigo-400",
    query: { triage_status: "applied" },
  },
  {
    id: "red",
    label: "Red Flares",
    dotClass: "bg-rose-400",
    query: { flare: "red", triage_status: "scored" },
  },
];

const PAGE_LIMIT = 50;

const SALARY_STATUS_LABELS: Record<SalaryStatus, string> = {
  meets_floor: "Meets Floor",
  straddles_floor: "Straddles Floor",
  unlisted: "Unlisted",
  below_floor: "Below Floor",
};

const WORKPLACE_LABELS: Record<"remote" | "hybrid" | "onsite", string> = {
  remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On-site",
};

export function FlareFeedPage() {
  const [activeTab, setActiveTab] = useState<FeedTabId>("green");
  const [territoryId, setTerritoryId] = useState<string>("");
  const [companyId, setCompanyId] = useState<string>("");
  const [salaryStatus, setSalaryStatus] = useState<SalaryStatus | "">("");
  const [workplaceType, setWorkplaceType] = useState<
    "" | "remote" | "hybrid" | "onsite"
  >("");
  const [hideLeetcode, setHideLeetcode] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [tailorJob, setTailorJob] = useState<JobDetailResponse | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [dismissDialogOpen, setDismissDialogOpen] = useState(false);
  const [dismissError, setDismissError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const searchInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setOffset(0);
    }, 200);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const tabConfig = TABS.find((t) => t.id === activeTab) ?? TABS[0];

  const queryParams = useMemo<ListJobsParams>(
    () => ({
      ...tabConfig.query,
      sort: "posted_desc",
      territory_id: territoryId || undefined,
      company_id: companyId || undefined,
      salary_status: salaryStatus || undefined,
      workplace_type: workplaceType || undefined,
      requires_leetcode: hideLeetcode ? false : undefined,
      search: debouncedSearch || undefined,
      limit: PAGE_LIMIT,
      offset,
    }),
    [
      tabConfig,
      territoryId,
      companyId,
      salaryStatus,
      workplaceType,
      hideLeetcode,
      debouncedSearch,
      offset,
    ],
  );

  const jobsQuery = useJobs(queryParams);
  const companiesQuery = useCompanies();
  const territoriesQuery = useTerritories();
  const updateStatusMutation = useUpdateJobStatus();
  const bulkDismissMutation = useBulkDismissJobs();

  const items = useMemo(() => jobsQuery.data?.items ?? [], [jobsQuery.data]);
  const total = jobsQuery.data?.total ?? 0;

  const activeFilterLabels = useMemo(() => {
    const labels: string[] = [];
    if (territoryId) {
      const territory = (territoriesQuery.data ?? []).find(
        (item) => item.id === territoryId || item.slug === territoryId,
      );
      labels.push(`Territory: ${territory?.label ?? territoryId}`);
    }
    if (companyId) {
      const company = (companiesQuery.data ?? []).find(
        (item) => item.id === companyId,
      );
      labels.push(`Company: ${company?.name ?? companyId}`);
    }
    if (salaryStatus) {
      labels.push(`Salary: ${SALARY_STATUS_LABELS[salaryStatus]}`);
    }
    if (workplaceType) {
      labels.push(`Workplace: ${WORKPLACE_LABELS[workplaceType]}`);
    }
    if (hideLeetcode) {
      labels.push("LeetCode: Hidden");
    }
    if (debouncedSearch) {
      labels.push(`Search: "${debouncedSearch}"`);
    }
    return labels;
  }, [
    territoryId,
    companyId,
    salaryStatus,
    workplaceType,
    hideLeetcode,
    debouncedSearch,
    territoriesQuery.data,
    companiesQuery.data,
  ]);

  useEffect(() => {
    if (items.length === 0) {
      setSelectedJobId(null);
      return;
    }
    if (!selectedJobId || !items.some((j) => j.id === selectedJobId)) {
      setSelectedJobId(items[0].id);
    }
  }, [items, selectedJobId]);

  const jobDetailQuery = useJobDetail(selectedJobId);
  const activeTailorJob =
    tailorJob && jobDetailQuery.data?.id === tailorJob.id
      ? jobDetailQuery.data
      : tailorJob;

  const companyNameMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const company of companiesQuery.data ?? []) {
      map.set(company.id, company.name);
    }
    return map;
  }, [companiesQuery.data]);

  const handleTriage = useCallback(
    (jobId: string, status: ManualTriageStatus) => {
      setActionError(null);
      updateStatusMutation.mutate(
        { jobId, payload: { triage_status: status } },
        {
          onError: (err) => {
            const msg =
              err instanceof ApiError ? err.detail : "Failed to update job status.";
            setActionError(msg);
          },
        },
      );
    },
    [updateStatusMutation],
  );

  const handleSaveNotes = useCallback(
    async (jobId: string, notes: string) => {
      setActionError(null);
      try {
        await updateStatusMutation.mutateAsync({
          jobId,
          payload: { notes },
        });
      } catch (err) {
        const msg =
          err instanceof ApiError ? err.detail : "Failed to save notes.";
        setActionError(msg);
        throw err;
      }
    },
    [updateStatusMutation],
  );

  const openDismissDialog = () => {
    setDismissError(null);
    setStatusMessage(null);
    setDismissDialogOpen(true);
  };

  const closeDismissDialog = () => {
    setDismissDialogOpen(false);
    setDismissError(null);
  };

  const handleConfirmDismiss = () => {
    setDismissError(null);
    const params: DismissBulkJobsParams = {
      ...tabConfig.query,
      territory_id: territoryId || undefined,
      company_id: companyId || undefined,
      salary_status: salaryStatus || undefined,
      workplace_type: workplaceType || undefined,
      requires_leetcode: hideLeetcode ? false : undefined,
      search: debouncedSearch || undefined,
    };
    bulkDismissMutation.mutate(params, {
      onSuccess: (result) => {
        setDismissDialogOpen(false);
        setOffset(0);
        setSelectedJobId(null);
        setMobileDrawerOpen(false);
        setStatusMessage(
          `Dismissed ${result.dismissed} ${
            result.dismissed === 1 ? "role" : "roles"
          } from ${tabConfig.label}.`,
        );
      },
      onError: (err) => {
        setDismissError(
          err instanceof ApiError ? err.detail : "Failed to dismiss jobs.",
        );
      },
    });
  };

  useTriageShortcuts({
    jobs: items,
    selectedJobId,
    onSelectJob: (id) => {
      setSelectedJobId(id);
    },
    onTriage: handleTriage,
    onFocusSearch: () => searchInputRef.current?.focus(),
    onCloseMobileDetail: () => setMobileDrawerOpen(false),
  });

  const handleSelectTab = (tab: FeedTabId) => {
    setActiveTab(tab);
    setOffset(0);
    setSelectedJobId(null);
    setMobileDrawerOpen(false);
    setActionError(null);
    setStatusMessage(null);
    setDismissDialogOpen(false);
    setDismissError(null);
  };

  const clearFilters = () => {
    setTerritoryId("");
    setCompanyId("");
    setSalaryStatus("");
    setWorkplaceType("");
    setHideLeetcode(false);
    setSearchInput("");
    setDebouncedSearch("");
    setOffset(0);
  };

  const hasFilters = Boolean(
    territoryId ||
      companyId ||
      salaryStatus ||
      workplaceType ||
      hideLeetcode ||
      searchInput,
  );

  const supportsBulkDismiss =
    activeTab === "green" || activeTab === "amber" || activeTab === "red";

  return (
    <div className="flex h-[calc(100vh-3.5rem)] flex-col lg:h-screen">
      {/* Top Tabs & Filters */}
      <div className="border-b border-slate-800 bg-[#0c1220] px-4 pt-3 pb-3">
        <div
          role="tablist"
          aria-label="Flare triage categories"
          className="flex flex-wrap items-center gap-1.5"
        >
          {TABS.map((tab) => {
            const active = tab.id === activeTab;
            return (
              <button
                key={tab.id}
                role="tab"
                type="button"
                aria-selected={active}
                onClick={() => handleSelectTab(tab.id)}
                className={`inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  active
                    ? "bg-slate-800 text-slate-50 ring-1 ring-inset ring-slate-700"
                    : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
                }`}
              >
                <span className={`h-2 w-2 rounded-full ${tab.dotClass}`} />
                {tab.label}
              </button>
            );
          })}

          <div className="ml-auto flex items-center gap-2">
            <span className="font-mono-tabular text-xs text-slate-400">
              {total} {total === 1 ? "role" : "roles"}
            </span>
            {supportsBulkDismiss && (
              <button
                type="button"
                onClick={openDismissDialog}
                disabled={total === 0 || jobsQuery.isLoading}
                className="inline-flex items-center gap-1 rounded-lg border border-rose-500/40 bg-rose-950/40 px-2.5 py-1 text-xs font-medium text-rose-200 transition hover:bg-rose-900/50 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <XCircle className="h-3.5 w-3.5" />
                Dismiss all
              </button>
            )}
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <div className="relative min-w-[180px] flex-1">
            <Search className="pointer-events-none absolute top-2.5 left-2.5 h-3.5 w-3.5 text-slate-500" />
            <input
              ref={searchInputRef}
              type="search"
              aria-label="Search roles"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search title, team, or keywords ( / )"
              className="w-full rounded-lg border border-slate-800 bg-[#090d16] py-1.5 pr-3 pl-8 text-xs text-slate-100 placeholder:text-slate-500 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter by Territory"
            value={territoryId}
            onChange={(e) => {
              setTerritoryId(e.target.value);
              setOffset(0);
            }}
            className="rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-200 focus:border-emerald-500/60 focus:outline-none"
          >
            <option value="">All Territories</option>
            {(territoriesQuery.data ?? []).map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by Company"
            value={companyId}
            onChange={(e) => {
              setCompanyId(e.target.value);
              setOffset(0);
            }}
            className="rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-200 focus:border-emerald-500/60 focus:outline-none"
          >
            <option value="">All Companies</option>
            {(companiesQuery.data ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by Salary Status"
            value={salaryStatus}
            onChange={(e) => {
              setSalaryStatus(e.target.value as SalaryStatus | "");
              setOffset(0);
            }}
            className="rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-200 focus:border-emerald-500/60 focus:outline-none"
          >
            <option value="">All Salaries</option>
            <option value="meets_floor">Meets Floor</option>
            <option value="straddles_floor">Straddles Floor</option>
            <option value="unlisted">Unlisted</option>
            <option value="below_floor">Below Floor</option>
          </select>

          <select
            aria-label="Filter by Workplace"
            value={workplaceType}
            onChange={(e) => {
              setWorkplaceType(e.target.value as "" | "remote" | "hybrid" | "onsite");
              setOffset(0);
            }}
            className="rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-200 focus:border-emerald-500/60 focus:outline-none"
          >
            <option value="">All Workplaces</option>
            <option value="remote">Remote</option>
            <option value="hybrid">Hybrid</option>
            <option value="onsite">On-site</option>
          </select>

          <button
            type="button"
            aria-pressed={hideLeetcode}
            onClick={() => {
              setHideLeetcode((prev) => !prev);
              setOffset(0);
            }}
            className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
              hideLeetcode
                ? "border-violet-500/50 bg-violet-500/15 text-violet-200"
                : "border-slate-800 bg-[#090d16] text-slate-300 hover:border-slate-700 hover:text-slate-100"
            }`}
          >
            Hide LeetCode
          </button>

          {hasFilters && (
            <button
              type="button"
              onClick={clearFilters}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
            >
              <RotateCcw className="h-3 w-3" />
              Clear
            </button>
          )}
        </div>

        {actionError && (
          <div
            role="alert"
            className="mt-2 rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-1.5 text-xs text-rose-200"
          >
            {actionError}
          </div>
        )}
        {statusMessage && (
          <div
            role="status"
            className="mt-2 rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-3 py-1.5 text-xs text-emerald-200"
          >
            {statusMessage}
          </div>
        )}
      </div>

      {/* Split Pane */}
      <div className="relative flex min-h-0 flex-1">
        {/* Left List Pane */}
        <div className="flex w-full flex-col border-r border-slate-800/90 bg-[#090d16] lg:w-[420px] lg:shrink-0">
          <div className="flex-1 overflow-y-auto">
            {jobsQuery.isLoading ? (
              <div className="p-6 text-xs text-slate-400">
                Loading Flare Feed...
              </div>
            ) : jobsQuery.isError ? (
              <div className="p-6 text-xs text-rose-300">
                Could not load jobs:{" "}
                {jobsQuery.error instanceof ApiError
                  ? jobsQuery.error.detail
                  : "Network error"}
              </div>
            ) : items.length === 0 ? (
              <div className="p-8 text-center">
                <p className="text-sm font-medium text-slate-300">
                  No roles match this view
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  Launch an Expedition or adjust filters to inspect other Flares.
                </p>
              </div>
            ) : (
              items.map((job) => (
                <JobListItem
                  key={job.id}
                  job={job}
                  companyName={companyNameMap.get(job.company_id) ?? job.company_id}
                  selected={job.id === selectedJobId}
                  onSelect={(id) => {
                    setSelectedJobId(id);
                    setMobileDrawerOpen(true);
                  }}
                />
              ))
            )}
          </div>

          {total > PAGE_LIMIT && (
            <div className="flex items-center justify-between border-t border-slate-800 bg-[#0c1220] px-4 py-2 text-xs text-slate-400">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_LIMIT))}
                className="rounded border border-slate-700 px-2.5 py-1 text-slate-200 disabled:opacity-40"
              >
                Previous
              </button>
              <span className="font-mono-tabular">
                {offset + 1}–{Math.min(offset + PAGE_LIMIT, total)} of {total}
              </span>
              <button
                type="button"
                disabled={offset + PAGE_LIMIT >= total}
                onClick={() => setOffset(offset + PAGE_LIMIT)}
                className="rounded border border-slate-700 px-2.5 py-1 text-slate-200 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          )}
        </div>

        {/* Desktop Split-Pane Inspector */}
        <div className="hidden min-w-0 flex-1 lg:block">
          <JobInspector
            job={jobDetailQuery.data}
            companyName={
              jobDetailQuery.data
                ? companyNameMap.get(jobDetailQuery.data.company_id) ??
                  jobDetailQuery.data.company_id
                : ""
            }
            isLoading={Boolean(selectedJobId) && jobDetailQuery.isLoading}
            isUpdating={updateStatusMutation.isPending}
            onTriage={handleTriage}
            onSaveNotes={handleSaveNotes}
            onTailorResume={(job) => setTailorJob(job)}
          />
        </div>

        {/* Mobile Full-Height Inspector Drawer */}
        {mobileDrawerOpen && selectedJobId && (
          <div className="fixed inset-0 z-50 bg-[#0b1120] lg:hidden">
            <JobInspector
              job={jobDetailQuery.data}
              companyName={
                jobDetailQuery.data
                  ? companyNameMap.get(jobDetailQuery.data.company_id) ??
                    jobDetailQuery.data.company_id
                  : ""
              }
              isLoading={jobDetailQuery.isLoading}
              isUpdating={updateStatusMutation.isPending}
              onTriage={handleTriage}
              onSaveNotes={handleSaveNotes}
              onTailorResume={(job) => setTailorJob(job)}
              onCloseMobile={() => setMobileDrawerOpen(false)}
            />
          </div>
        )}
      </div>

      {dismissDialogOpen && (
        <DismissAllDialog
          tabLabel={tabConfig.label}
          count={total}
          filters={activeFilterLabels}
          isPending={bulkDismissMutation.isPending}
          error={dismissError}
          onCancel={closeDismissDialog}
          onConfirm={handleConfirmDismiss}
        />
      )}

      <TailorResumeDrawer
        job={activeTailorJob}
        onClose={() => setTailorJob(null)}
      />
    </div>
  );
}
