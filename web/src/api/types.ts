import type { components, operations } from "./generated";

export type Schemas = components["schemas"];

export type HealthResponse = Schemas["HealthResponse"];
export type CompanyResponse = Schemas["CompanyResponse"];
export type CompanyCreate = Schemas["CompanyCreate"];
export type CompanyUpdate = Schemas["CompanyUpdate"];
export type CompanyCheckRequest = Schemas["CompanyCheckRequest"];
export type CompanyCheckItem = Schemas["CompanyCheckItem"];
export type CompanyCheckResponse = Schemas["CompanyCheckResponse"];
export type CompanyTestRequest = Schemas["CompanyTestRequest"];
export type CompanyTestResponse = Schemas["CompanyTestResponse"];
export type CompanyUrlParseRequest = Schemas["CompanyUrlParseRequest"];
export type CompanyUrlParseResponse = Schemas["CompanyUrlParseResponse"];

export type TerritoryResponse = Schemas["TerritoryResponse"];
export type TerritoryUpsert = Schemas["TerritoryUpsert"];
export type TerritoryBulkUpdateRequest = Schemas["TerritoryBulkUpdateRequest"];

export type ExpeditionCreateRequest = Schemas["ExpeditionCreateRequest"];
export type ExpeditionStats = Schemas["ExpeditionStats"];
export type ExpeditionResponse = Schemas["ExpeditionResponse"];
export type ExpeditionScoreRequest = Schemas["ExpeditionScoreRequest"];
export type ExpeditionScoreResponse = Schemas["ExpeditionScoreResponse"];
export type ScorerProviderName = ExpeditionScoreResponse["provider"];

export type JobSummaryResponse = Schemas["JobSummaryResponse"];
export type JobDetailResponse = Schemas["JobDetailResponse"];
export type JobListResponse = Schemas["JobListResponse"];
export type JobStatusUpdateRequest = Schemas["JobStatusUpdateRequest"];
export type ManualTriageStatus = NonNullable<JobStatusUpdateRequest["triage_status"]>;
export type ListJobsParams = NonNullable<
  operations["list_jobs_api_v1_jobs_get"]["parameters"]["query"]
>;
export type DismissBulkJobsParams = NonNullable<
  operations["dismiss_bulk_jobs_api_v1_jobs_dismiss_bulk_post"]["parameters"]["query"]
>;
export type BulkDismissResponse = Schemas["BulkDismissResponse"];
export type SalaryStatus = NonNullable<ListJobsParams["salary_status"]>;

export type WorkAuthorization = Schemas["WorkAuthorization"];
export type RoleArchetype = Schemas["RoleArchetype"];
export type SkillCategory = Schemas["SkillCategory"];
export type NonExperienceGuardrail = Schemas["NonExperienceGuardrail"];
export type ExperienceHighlight = Schemas["ExperienceHighlight"];
export type VerifiedFact = Schemas["VerifiedFact"];
export type DossierUpsertRequest = Schemas["DossierUpsertRequest"];
export type DossierAppendRequest = Schemas["DossierAppendRequest"];
export type DossierYamlImportRequest = Schemas["DossierYamlImportRequest"];
export type DossierYamlExportResponse = Schemas["DossierYamlExportResponse"];
export type DossierResponse = Schemas["DossierResponse"];

export type CandidateHeaderInput = Schemas["CandidateHeaderInput"];
export type TailorGapQuestion = Schemas["TailorGapQuestion"];
export type TailorGapAnswerInput = Schemas["TailorGapAnswerInput"];
export type GapDisposition = TailorGapAnswerInput["status"];
export type TailorGapAnswerRecord = Schemas["TailorGapAnswerRecord"];
export type TailoredSkillGroup = Schemas["TailoredSkillGroup"];
export type TailoredExperienceSection = Schemas["TailoredExperienceSection"];
export type TailoredResumeContent = Schemas["TailoredResumeContent"];
export type GapTalkingPoint = Schemas["GapTalkingPoint"];
export type InterviewPrepNotes = Schemas["InterviewPrepNotes"];
export type TailorSessionCreateRequest = Schemas["TailorSessionCreateRequest"];
export type TailorSessionConfirmRequest = Schemas["TailorSessionConfirmRequest"];
export type TailorSessionResponse = Schemas["TailorSessionResponse"];

export type FallbackTargetStatus = Schemas["FallbackTargetStatus"];
export type ScoringQueueStatusResponse = Schemas["ScoringQueueStatusResponse"];
export type ScoreAllResponse = Schemas["ScoreAllResponse"];
export type ScoringQueueResumeRequest = Schemas["ScoringQueueResumeRequest"];
export type ScoringQueueRetryResponse = Schemas["ScoringQueueRetryResponse"];
export type NotificationChannelsStatus = Schemas["NotificationChannelsStatus"];
export type ScheduleUpdateRequest = Schemas["ScheduleUpdateRequest"];
export type ScheduleResponse = Schemas["ScheduleResponse"];
export type NotificationChannelResult = Schemas["NotificationChannelResult"];
export type TestNotificationResponse = Schemas["TestNotificationResponse"];

export type HTTPValidationError = Schemas["HTTPValidationError"];
