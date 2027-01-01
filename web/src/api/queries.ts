import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
} from "@tanstack/react-query";
import { ApiError, apiClient } from "./client";
import type {
  BulkDismissResponse,
  CompanyCheckRequest,
  CompanyCreate,
  CompanyTestRequest,
  CompanyUpdate,
  CompanyUrlParseRequest,
  DismissBulkJobsParams,
  DossierAppendRequest,
  DossierUpsertRequest,
  DossierYamlImportRequest,
  ExpeditionCreateRequest,
  ExpeditionScoreRequest,
  JobDetailResponse,
  JobListResponse,
  JobStatusUpdateRequest,
  ListJobsParams,
  ScheduleUpdateRequest,
  ScoringQueueResumeRequest,
  TailorSessionConfirmRequest,
  TailorSessionCreateRequest,
  TerritoryBulkUpdateRequest,
} from "./types";

export const queryKeys = {
  health: ["health"] as const,
  companies: (enabled?: boolean | null) => ["companies", enabled ?? "all"] as const,
  territories: ["territories"] as const,
  expeditions: (limit = 20) => ["expeditions", limit] as const,
  jobs: (params: ListJobsParams) => ["jobs", params] as const,
  jobsRoot: ["jobs"] as const,
  jobDetail: (jobId: string) => ["jobDetail", jobId] as const,
  tailorSessions: (jobId: string) => ["tailorSessions", jobId] as const,
  tailorSession: (sessionId: string) => ["tailorSession", sessionId] as const,
  dossier: ["dossier"] as const,
  scoringQueue: ["scoringQueue"] as const,
  schedule: ["schedule"] as const,
};

export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: () => apiClient.getHealth(),
    retry: 1,
    refetchInterval: 30_000,
  });
}

export function useCompanies(enabled?: boolean | null) {
  return useQuery({
    queryKey: queryKeys.companies(enabled),
    queryFn: () => apiClient.listCompanies(enabled),
  });
}

export function useCreateCompany() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: CompanyCreate) => apiClient.createCompany(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["companies"] });
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
    },
  });
}

export function useUpdateCompany() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ companyId, payload }: { companyId: string; payload: CompanyUpdate }) =>
      apiClient.updateCompany(companyId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["companies"] });
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
      void qc.invalidateQueries({ queryKey: ["jobDetail"] });
    },
  });
}

export function useDeleteCompany() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (companyId: string) => apiClient.deleteCompany(companyId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["companies"] });
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
    },
  });
}

export function useCheckCompanies() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload?: CompanyCheckRequest | null) => apiClient.checkCompanies(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["companies"] });
    },
  });
}

export function useTestCompany() {
  return useMutation({
    mutationFn: (payload: CompanyTestRequest) => apiClient.testCompany(payload),
  });
}

export function useParseCompanyUrl() {
  return useMutation({
    mutationFn: (payload: CompanyUrlParseRequest) => apiClient.parseCompanyUrl(payload),
  });
}

export function useTerritories() {
  return useQuery({
    queryKey: queryKeys.territories,
    queryFn: () => apiClient.listTerritories(),
  });
}

export function useReplaceTerritories() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: TerritoryBulkUpdateRequest) => apiClient.replaceTerritories(payload),
    onSuccess: (updated) => {
      qc.setQueryData(queryKeys.territories, updated);
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
    },
  });
}

export function useExpeditions(limit = 20) {
  return useQuery({
    queryKey: queryKeys.expeditions(limit),
    queryFn: () => apiClient.listExpeditions(limit),
  });
}

export function useTriggerExpedition() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload?: ExpeditionCreateRequest | null) => apiClient.triggerExpedition(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["expeditions"] });
      void qc.invalidateQueries({ queryKey: ["companies"] });
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
      void qc.invalidateQueries({ queryKey: queryKeys.scoringQueue });
    },
  });
}

export function useScoreExpedition() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      expeditionId,
      payload,
    }: {
      expeditionId: string;
      payload: ExpeditionScoreRequest;
    }) => apiClient.scoreExpedition(expeditionId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["expeditions"] });
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
      void qc.invalidateQueries({ queryKey: ["jobDetail"] });
    },
  });
}

export function useJobs(params: ListJobsParams) {
  return useQuery({
    queryKey: queryKeys.jobs(params),
    queryFn: () => apiClient.listJobs(params),
  });
}

export function useJobDetail(jobId: string | null) {
  return useQuery({
    queryKey: queryKeys.jobDetail(jobId ?? ""),
    queryFn: () => apiClient.getJob(jobId!),
    enabled: Boolean(jobId),
  });
}

interface UpdateJobStatusMutationContext {
  previousLists: Array<[QueryKey, JobListResponse | undefined]>;
  previousDetail: JobDetailResponse | undefined;
}

export function useUpdateJobStatus() {
  const qc = useQueryClient();
  return useMutation<
    JobDetailResponse,
    Error,
    { jobId: string; payload: JobStatusUpdateRequest },
    UpdateJobStatusMutationContext
  >({
    mutationFn: ({ jobId, payload }) => apiClient.updateJobStatus(jobId, payload),
    onMutate: async ({ jobId, payload }) => {
      await qc.cancelQueries({ queryKey: queryKeys.jobsRoot });
      await qc.cancelQueries({ queryKey: queryKeys.jobDetail(jobId) });

      const previousLists = qc.getQueriesData<JobListResponse>({
        queryKey: queryKeys.jobsRoot,
      });
      const previousDetail = qc.getQueryData<JobDetailResponse>(queryKeys.jobDetail(jobId));

      if (payload.triage_status) {
        const nextStatus = payload.triage_status;
        for (const [key, list] of previousLists) {
          if (!list) continue;
          const queryParams = (Array.isArray(key) ? key[1] : undefined) as
            | ListJobsParams
            | undefined;
          const matchesTabStatus =
            !queryParams?.triage_status || queryParams.triage_status === nextStatus;

          if (!matchesTabStatus) {
            const filtered = list.items.filter((item) => item.id !== jobId);
            if (filtered.length !== list.items.length) {
              qc.setQueryData<JobListResponse>(key, {
                ...list,
                total: Math.max(0, list.total - 1),
                items: filtered,
              });
            }
          } else {
            qc.setQueryData<JobListResponse>(key, {
              ...list,
              items: list.items.map((item) =>
                item.id === jobId ? { ...item, triage_status: nextStatus } : item,
              ),
            });
          }
        }
      }

      if (previousDetail) {
        qc.setQueryData<JobDetailResponse>(queryKeys.jobDetail(jobId), {
          ...previousDetail,
          triage_status: payload.triage_status ?? previousDetail.triage_status,
          notes: payload.notes !== undefined ? payload.notes : previousDetail.notes,
          applied_tailor_session_id:
            payload.applied_tailor_session_id !== undefined
              ? payload.applied_tailor_session_id
              : previousDetail.applied_tailor_session_id,
        });
      }

      return { previousLists, previousDetail };
    },
    onError: (_error, { jobId }, context) => {
      if (!context) return;
      for (const [key, list] of context.previousLists) {
        qc.setQueryData(key, list);
      }
      if (context.previousDetail !== undefined) {
        qc.setQueryData(queryKeys.jobDetail(jobId), context.previousDetail);
      }
    },
    onSuccess: (updated, { jobId }) => {
      qc.setQueryData(queryKeys.jobDetail(jobId), updated);
    },
    onSettled: (_data, _error, { jobId }) => {
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
      void qc.invalidateQueries({ queryKey: queryKeys.jobDetail(jobId) });
    },
  });
}

export function useBulkDismissJobs() {
  const qc = useQueryClient();
  return useMutation<BulkDismissResponse, Error, DismissBulkJobsParams>({
    mutationFn: (params) => apiClient.dismissBulkJobs(params),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
      void qc.invalidateQueries({ queryKey: ["jobDetail"] });
    },
  });
}

export function useDossier() {
  return useQuery({
    queryKey: queryKeys.dossier,
    queryFn: async () => {
      try {
        return await apiClient.getDossier();
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          return null;
        }
        throw err;
      }
    },
  });
}

export function useUpsertDossier() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: DossierUpsertRequest) => apiClient.upsertDossier(payload),
    onSuccess: (updated) => {
      qc.setQueryData(queryKeys.dossier, updated);
    },
  });
}

export function useAppendDossier() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: DossierAppendRequest) => apiClient.appendDossier(payload),
    onSuccess: (updated) => {
      qc.setQueryData(queryKeys.dossier, updated);
    },
  });
}

export function useImportDossierYaml() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: DossierYamlImportRequest) => apiClient.importDossierYaml(payload),
    onSuccess: (updated) => {
      qc.setQueryData(queryKeys.dossier, updated);
    },
  });
}

export function useExportDossierYaml() {
  return useMutation({
    mutationFn: () => apiClient.exportDossierYaml(),
  });
}

export function useJobTailorSessions(jobId: string | null, enabled = true) {
  return useQuery({
    queryKey: queryKeys.tailorSessions(jobId ?? ""),
    queryFn: () => apiClient.listJobTailorSessions(jobId!),
    enabled: Boolean(jobId) && enabled,
  });
}

export function useTailorSession(sessionId: string | null) {
  return useQuery({
    queryKey: queryKeys.tailorSession(sessionId ?? ""),
    queryFn: () => apiClient.getTailorSession(sessionId!),
    enabled: Boolean(sessionId),
  });
}

export function useCreateTailorSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      jobId,
      payload,
    }: {
      jobId: string;
      payload?: TailorSessionCreateRequest | null;
    }) => apiClient.createTailorSession(jobId, payload),
    onSuccess: (session, { jobId }) => {
      qc.setQueryData(queryKeys.tailorSession(session.id), session);
      void qc.invalidateQueries({ queryKey: queryKeys.tailorSessions(jobId) });
      if (session.status === "completed") {
        void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
        void qc.invalidateQueries({ queryKey: queryKeys.jobDetail(jobId) });
      }
    },
  });
}

export function useConfirmTailorSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      sessionId,
      payload,
    }: {
      sessionId: string;
      jobId: string;
      payload: TailorSessionConfirmRequest;
    }) => apiClient.confirmTailorSession(sessionId, payload),
    onSuccess: (session, { jobId }) => {
      qc.setQueryData(queryKeys.tailorSession(session.id), session);
      void qc.invalidateQueries({ queryKey: queryKeys.tailorSessions(jobId) });
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
      void qc.invalidateQueries({ queryKey: queryKeys.jobDetail(jobId) });
      void qc.invalidateQueries({ queryKey: queryKeys.dossier });
    },
  });
}

export function useScoringQueue() {
  return useQuery({
    queryKey: queryKeys.scoringQueue,
    queryFn: () => apiClient.getScoringQueue(),
    retry: 1,
    refetchInterval: (query) => {
      const data = query.state.data;
      if (
        data &&
        (data.status === "running" ||
          data.status === "cooling_down" ||
          data.queued_count > 0 ||
          data.in_flight_count > 0)
      ) {
        return 2_500;
      }
      return 30_000;
    },
  });
}

export function useScoreAllPending() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiClient.scoreAllPending(),
    onSuccess: (res) => {
      qc.setQueryData(queryKeys.scoringQueue, res.queue);
      void qc.invalidateQueries({ queryKey: queryKeys.scoringQueue });
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
    },
  });
}

export function usePauseScoringQueue() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiClient.pauseScoringQueue(),
    onSuccess: (updated) => {
      qc.setQueryData(queryKeys.scoringQueue, updated);
    },
  });
}

export function useResumeScoringQueue() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload?: ScoringQueueResumeRequest | null) =>
      apiClient.resumeScoringQueue(payload),
    onSuccess: (updated) => {
      qc.setQueryData(queryKeys.scoringQueue, updated);
    },
  });
}

export function useRetryFailedScoringQueue() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiClient.retryFailedScoringQueue(),
    onSuccess: (res) => {
      qc.setQueryData(queryKeys.scoringQueue, res.queue);
    },
  });
}

export function useSchedule() {
  return useQuery({
    queryKey: queryKeys.schedule,
    queryFn: () => apiClient.getSchedule(),
  });
}

export function useUpdateSchedule() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: ScheduleUpdateRequest) => apiClient.updateSchedule(payload),
    onSuccess: (updated) => {
      qc.setQueryData(queryKeys.schedule, updated);
    },
  });
}

export function useSendTestNotification() {
  return useMutation({
    mutationFn: () => apiClient.sendTestNotification(),
  });
}
