import type {
  BulkDismissResponse,
  CompanyCheckRequest,
  CompanyCheckResponse,
  CompanyCreate,
  CompanyResponse,
  CompanyTestRequest,
  CompanyTestResponse,
  CompanyUpdate,
  CompanyUrlParseRequest,
  CompanyUrlParseResponse,
  DossierAppendRequest,
  DossierResponse,
  DossierUpsertRequest,
  DismissBulkJobsParams,
  DossierYamlExportResponse,
  DossierYamlImportRequest,
  ExpeditionCreateRequest,
  ExpeditionResponse,
  ExpeditionScoreRequest,
  ExpeditionScoreResponse,
  HealthResponse,
  JobDetailResponse,
  JobListResponse,
  JobStatusUpdateRequest,
  ListJobsParams,
  ScheduleResponse,
  ScheduleUpdateRequest,
  ScoreAllResponse,
  ScoringQueueResumeRequest,
  ScoringQueueRetryResponse,
  ScoringQueueStatusResponse,
  TailorSessionConfirmRequest,
  TailorSessionCreateRequest,
  TailorSessionResponse,
  TerritoryBulkUpdateRequest,
  TerritoryResponse,
  TestNotificationResponse,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly rawDetail: unknown;

  constructor(status: number, detail: string, rawDetail?: unknown) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.rawDetail = rawDetail;
  }
}

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL ?? "";
  return configured.replace(/\/+$/, "");
}

function buildUrl(
  path: string,
  query?: Record<string, string | number | boolean | null | undefined>,
): string {
  const base = getApiBaseUrl();
  const params = new URLSearchParams();
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        params.set(key, String(value));
      }
    }
  }
  const qs = params.toString();
  return `${base}${path}${qs ? `?${qs}` : ""}`;
}

export function extractErrorDetail(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== "object") {
    return fallback;
  }
  const detail = (payload as { detail?: unknown }).detail;
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const messages = detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object") {
          const entry = item as { loc?: unknown[]; msg?: unknown };
          const loc = Array.isArray(entry.loc)
            ? entry.loc.filter((part) => part !== "body").join(".")
            : "";
          const msg = typeof entry.msg === "string" ? entry.msg : "";
          return loc && msg ? `${loc}: ${msg}` : msg || loc;
        }
        return "";
      })
      .filter(Boolean);
    if (messages.length > 0) {
      return messages.join("; ");
    }
  }
  return fallback;
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  query?: Record<string, string | number | boolean | null | undefined>,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(buildUrl(path, query), {
    ...init,
    headers,
  });

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) {
    const fallback = `${response.status} ${response.statusText}`.trim();
    const detail = extractErrorDetail(parsed, fallback);
    throw new ApiError(response.status, detail, parsed);
  }

  return parsed as T;
}

export const apiClient = {
  getHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>("/health");
  },

  listCompanies(enabled?: boolean | null): Promise<CompanyResponse[]> {
    return requestJson<CompanyResponse[]>("/api/v1/companies", {}, { enabled });
  },

  createCompany(payload: CompanyCreate): Promise<CompanyResponse> {
    return requestJson<CompanyResponse>("/api/v1/companies", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateCompany(companyId: string, payload: CompanyUpdate): Promise<CompanyResponse> {
    return requestJson<CompanyResponse>(`/api/v1/companies/${encodeURIComponent(companyId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  deleteCompany(companyId: string): Promise<void> {
    return requestJson<void>(`/api/v1/companies/${encodeURIComponent(companyId)}`, {
      method: "DELETE",
    });
  },

  checkCompanies(payload?: CompanyCheckRequest | null): Promise<CompanyCheckResponse> {
    return requestJson<CompanyCheckResponse>("/api/v1/companies/check", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    });
  },

  testCompany(payload: CompanyTestRequest): Promise<CompanyTestResponse> {
    return requestJson<CompanyTestResponse>("/api/v1/companies/test", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  parseCompanyUrl(payload: CompanyUrlParseRequest): Promise<CompanyUrlParseResponse> {
    return requestJson<CompanyUrlParseResponse>("/api/v1/companies/parse-url", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listTerritories(): Promise<TerritoryResponse[]> {
    return requestJson<TerritoryResponse[]>("/api/v1/territories");
  },

  replaceTerritories(payload: TerritoryBulkUpdateRequest): Promise<TerritoryResponse[]> {
    return requestJson<TerritoryResponse[]>("/api/v1/territories", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  listExpeditions(limit = 20): Promise<ExpeditionResponse[]> {
    return requestJson<ExpeditionResponse[]>("/api/v1/expeditions", {}, { limit });
  },

  getExpedition(expeditionId: string): Promise<ExpeditionResponse> {
    return requestJson<ExpeditionResponse>(
      `/api/v1/expeditions/${encodeURIComponent(expeditionId)}`,
    );
  },

  triggerExpedition(payload?: ExpeditionCreateRequest | null): Promise<ExpeditionResponse> {
    return requestJson<ExpeditionResponse>("/api/v1/expeditions", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    });
  },

  scoreExpedition(
    expeditionId: string,
    payload: ExpeditionScoreRequest,
  ): Promise<ExpeditionScoreResponse> {
    return requestJson<ExpeditionScoreResponse>(
      `/api/v1/expeditions/${encodeURIComponent(expeditionId)}/score`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    );
  },

  listJobs(params: ListJobsParams = {}): Promise<JobListResponse> {
    return requestJson<JobListResponse>("/api/v1/jobs", {}, params);
  },

  getJob(jobId: string): Promise<JobDetailResponse> {
    return requestJson<JobDetailResponse>(`/api/v1/jobs/${encodeURIComponent(jobId)}`);
  },

  updateJobStatus(jobId: string, payload: JobStatusUpdateRequest): Promise<JobDetailResponse> {
    return requestJson<JobDetailResponse>(`/api/v1/jobs/${encodeURIComponent(jobId)}/status`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  dismissBulkJobs(params: DismissBulkJobsParams): Promise<BulkDismissResponse> {
    return requestJson<BulkDismissResponse>(
      "/api/v1/jobs/dismiss-bulk",
      { method: "POST" },
      params,
    );
  },

  getDossier(): Promise<DossierResponse> {
    return requestJson<DossierResponse>("/api/v1/dossier");
  },

  upsertDossier(payload: DossierUpsertRequest): Promise<DossierResponse> {
    return requestJson<DossierResponse>("/api/v1/dossier", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  appendDossier(payload: DossierAppendRequest): Promise<DossierResponse> {
    return requestJson<DossierResponse>("/api/v1/dossier", {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  importDossierYaml(payload: DossierYamlImportRequest): Promise<DossierResponse> {
    return requestJson<DossierResponse>("/api/v1/dossier/import-yaml", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  exportDossierYaml(): Promise<DossierYamlExportResponse> {
    return requestJson<DossierYamlExportResponse>("/api/v1/dossier/export-yaml");
  },

  createTailorSession(
    jobId: string,
    payload?: TailorSessionCreateRequest | null,
  ): Promise<TailorSessionResponse> {
    return requestJson<TailorSessionResponse>(
      `/api/v1/jobs/${encodeURIComponent(jobId)}/tailor/sessions`,
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      },
    );
  },

  listJobTailorSessions(jobId: string): Promise<TailorSessionResponse[]> {
    return requestJson<TailorSessionResponse[]>(
      `/api/v1/jobs/${encodeURIComponent(jobId)}/tailor/sessions`,
    );
  },

  getTailorSession(sessionId: string): Promise<TailorSessionResponse> {
    return requestJson<TailorSessionResponse>(
      `/api/v1/tailor/sessions/${encodeURIComponent(sessionId)}`,
    );
  },

  confirmTailorSession(
    sessionId: string,
    payload: TailorSessionConfirmRequest,
  ): Promise<TailorSessionResponse> {
    return requestJson<TailorSessionResponse>(
      `/api/v1/tailor/sessions/${encodeURIComponent(sessionId)}/confirm`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    );
  },

  getTailorPdfUrl(sessionId: string, download = false): string {
    return buildUrl(
      `/api/v1/tailor/sessions/${encodeURIComponent(sessionId)}/pdf`,
      download ? { download: true } : undefined,
    );
  },

  getScoringQueue(): Promise<ScoringQueueStatusResponse> {
    return requestJson<ScoringQueueStatusResponse>("/api/v1/scoring/queue");
  },

  scoreAllPending(): Promise<ScoreAllResponse> {
    return requestJson<ScoreAllResponse>("/api/v1/scoring/score-all", {
      method: "POST",
    });
  },

  pauseScoringQueue(): Promise<ScoringQueueStatusResponse> {
    return requestJson<ScoringQueueStatusResponse>("/api/v1/scoring/queue/pause", {
      method: "POST",
    });
  },

  resumeScoringQueue(
    payload?: ScoringQueueResumeRequest | null,
  ): Promise<ScoringQueueStatusResponse> {
    return requestJson<ScoringQueueStatusResponse>("/api/v1/scoring/queue/resume", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    });
  },

  retryFailedScoringQueue(): Promise<ScoringQueueRetryResponse> {
    return requestJson<ScoringQueueRetryResponse>("/api/v1/scoring/queue/retry-failed", {
      method: "POST",
    });
  },

  getSchedule(): Promise<ScheduleResponse> {
    return requestJson<ScheduleResponse>("/api/v1/schedule");
  },

  updateSchedule(payload: ScheduleUpdateRequest): Promise<ScheduleResponse> {
    return requestJson<ScheduleResponse>("/api/v1/schedule", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  sendTestNotification(): Promise<TestNotificationResponse> {
    return requestJson<TestNotificationResponse>("/api/v1/notifications/test", {
      method: "POST",
    });
  },
};
