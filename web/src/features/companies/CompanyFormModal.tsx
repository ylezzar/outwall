import {
  AlertCircle,
  CheckCircle2,
  Code2,
  Link2,
  Loader2,
  PlugZap,
  X,
} from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../../api/client";
import {
  useCreateCompany,
  useParseCompanyUrl,
  useTestCompany,
  useUpdateCompany,
} from "../../api/queries";
import type { CompanyResponse, CompanyTestResponse } from "../../api/types";
import {
  COMPANY_ID_PATTERN,
  CONNECTOR_OPTIONS,
  WORKDAY_INSTANCE_PRESETS,
  formatQueriesInput,
  getDefaultConnectorConfig,
  getNumberConfigValue,
  getStringConfigValue,
  hydrateConnectorConfig,
  isSupportedConnectorType,
  mergeConnectorConfig,
  parseCommaSeparatedQueries,
  slugifyCompanyId,
  validateCompanyDraft,
  validateConnectorJsonText,
  type ConnectorType,
} from "./connectorSchemas";

interface CompanyFormModalProps {
  open: boolean;
  mode: "create" | "edit";
  initialCompany?: CompanyResponse | null;
  onClose: () => void;
  onSaved?: (company: CompanyResponse) => void;
}

export function CompanyFormModal({
  open,
  mode,
  initialCompany,
  onClose,
  onSaved,
}: CompanyFormModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const bodyKey = `${mode}:${initialCompany?.id ?? "new"}`;
  return (
    <CompanyFormModalBody
      key={bodyKey}
      mode={mode}
      initialCompany={initialCompany ?? null}
      onClose={onClose}
      onSaved={onSaved}
    />
  );
}

interface CompanyFormModalBodyProps {
  mode: "create" | "edit";
  initialCompany: CompanyResponse | null;
  onClose: () => void;
  onSaved?: (company: CompanyResponse) => void;
}

function CompanyFormModalBody({
  mode,
  initialCompany,
  onClose,
  onSaved,
}: CompanyFormModalBodyProps) {
  const initialType: ConnectorType =
    initialCompany && isSupportedConnectorType(initialCompany.connector_type)
      ? initialCompany.connector_type
      : "greenhouse";

  const initialConfig = initialCompany
    ? hydrateConnectorConfig(initialType, initialCompany.connector_config_json)
    : getDefaultConnectorConfig("greenhouse");

  const [careerUrl, setCareerUrl] = useState("");
  const [urlNotice, setUrlNotice] = useState<string | null>(null);
  const [urlError, setUrlError] = useState<string | null>(null);

  const [name, setName] = useState(initialCompany?.name ?? "");
  const [companyId, setCompanyId] = useState(initialCompany?.id ?? "");
  const [idManuallyEdited, setIdManuallyEdited] = useState(mode === "edit");
  const [connectorType, setConnectorType] = useState<ConnectorType>(initialType);
  const [config, setConfig] = useState<Record<string, unknown>>(initialConfig);
  const [appleQueriesText, setAppleQueriesText] = useState(
    initialType === "apple" ? formatQueriesInput(initialConfig) : "",
  );
  const [broadPortal, setBroadPortal] = useState(
    initialCompany?.broad_portal ?? false,
  );
  const [requiresLeetcode, setRequiresLeetcode] = useState(
    initialCompany?.requires_leetcode ?? false,
  );
  const [enabled, setEnabled] = useState(initialCompany?.enabled ?? true);

  const [advancedJsonMode, setAdvancedJsonMode] = useState(false);
  const [jsonText, setJsonText] = useState(() =>
    JSON.stringify(initialConfig, null, 2),
  );
  const [jsonError, setJsonError] = useState<string | null>(null);

  const [testResult, setTestResult] = useState<CompanyTestResponse | null>(null);
  const [testError, setTestError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const parseUrlMutation = useParseCompanyUrl();
  const testMutation = useTestCompany();
  const createMutation = useCreateCompany();
  const updateMutation = useUpdateCompany();

  const isSaving = createMutation.isPending || updateMutation.isPending;

  const applyConfig = (nextConfig: Record<string, unknown>, nextType = connectorType) => {
    setConfig(nextConfig);
    setJsonText(JSON.stringify(nextConfig, null, 2));
    setJsonError(null);
    if (nextType === "apple") {
      setAppleQueriesText(formatQueriesInput(nextConfig));
    }
    setTestResult(null);
    setTestError(null);
  };

  const updateGuidedField = (updates: Record<string, unknown>) => {
    const nextConfig = mergeConnectorConfig(config, updates);
    setConfig(nextConfig);
    setJsonText(JSON.stringify(nextConfig, null, 2));
    setJsonError(null);
    setTestResult(null);
    setTestError(null);
  };

  const handleNameChange = (nextName: string) => {
    setName(nextName);
    if (mode === "create" && !idManuallyEdited) {
      setCompanyId(slugifyCompanyId(nextName));
    }
    setFormError(null);
  };

  const handleIdChange = (nextId: string) => {
    setIdManuallyEdited(true);
    setCompanyId(nextId);
    setFormError(null);
  };

  const handleConnectorTypeChange = (nextTypeValue: string) => {
    if (!isSupportedConnectorType(nextTypeValue)) return;
    const nextConfig = getDefaultConnectorConfig(nextTypeValue);
    setConnectorType(nextTypeValue);
    applyConfig(nextConfig, nextTypeValue);
    if (
      mode === "create" &&
      (nextTypeValue === "apple" ||
        nextTypeValue === "amazon" ||
        nextTypeValue === "serpapi_google_jobs")
    ) {
      setBroadPortal(true);
    }
    setFormError(null);
  };

  const handleToggleAdvancedJson = () => {
    if (!advancedJsonMode) {
      setJsonText(JSON.stringify(config, null, 2));
      setJsonError(null);
      setAdvancedJsonMode(true);
      return;
    }

    const parsed = validateConnectorJsonText(jsonText);
    if (!parsed.ok) {
      setJsonError(parsed.error);
      return;
    }
    const hydrated = hydrateConnectorConfig(connectorType, parsed.value);
    setConfig(hydrated);
    if (connectorType === "apple") {
      setAppleQueriesText(formatQueriesInput(hydrated));
    }
    setJsonError(null);
    setAdvancedJsonMode(false);
  };

  const handleJsonTextChange = (nextRaw: string) => {
    setJsonText(nextRaw);
    setTestResult(null);
    setTestError(null);
    const parsed = validateConnectorJsonText(nextRaw);
    if (!parsed.ok) {
      setJsonError(parsed.error);
      return;
    }
    setJsonError(null);
    setConfig(parsed.value);
    if (connectorType === "apple") {
      setAppleQueriesText(formatQueriesInput(parsed.value));
    }
  };

  const resolveActiveConfig = (): Record<string, unknown> | null => {
    if (!advancedJsonMode) {
      return config;
    }
    const parsed = validateConnectorJsonText(jsonText);
    if (!parsed.ok) {
      setJsonError(parsed.error);
      return null;
    }
    return parsed.value;
  };

  const handleAutoFill = async () => {
    setUrlError(null);
    setUrlNotice(null);
    setFormError(null);
    const trimmed = careerUrl.trim();
    if (!trimmed) {
      setUrlError("Paste a supported ATS career portal URL first.");
      return;
    }
    try {
      const draft = await parseUrlMutation.mutateAsync({ url: trimmed });
      const nextType = isSupportedConnectorType(draft.connector_type)
        ? draft.connector_type
        : connectorType;
      const hydrated = hydrateConnectorConfig(nextType, draft.connector_config_json);
      setName(draft.name);
      if (mode === "create") {
        setCompanyId(draft.id);
        setIdManuallyEdited(false);
      }
      setConnectorType(nextType);
      setBroadPortal(draft.broad_portal);
      applyConfig(hydrated, nextType);
      setUrlNotice(`Auto-filled ${nextType} settings for ${draft.name}.`);
    } catch (err) {
      setUrlError(
        err instanceof ApiError
          ? err.detail
          : "Unable to parse career URL. Select a connector type below.",
      );
    }
  };

  const handleTestConnection = async () => {
    setTestResult(null);
    setTestError(null);
    const activeConfig = resolveActiveConfig();
    if (!activeConfig) {
      setTestError("Fix invalid JSON before testing the connection.");
      return;
    }
    try {
      const result = await testMutation.mutateAsync({
        connector_type: connectorType,
        connector_config_json: activeConfig,
      });
      setTestResult(result);
    } catch (err) {
      setTestError(
        err instanceof ApiError
          ? err.detail
          : "Connection test request failed.",
      );
    }
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setFormError(null);

    const activeConfig = resolveActiveConfig();
    if (!activeConfig) {
      setFormError("Fix invalid connector JSON before saving.");
      return;
    }

    const trimmedId = companyId.trim();
    const trimmedName = name.trim();
    const validationErr = validateCompanyDraft({
      id: trimmedId,
      name: trimmedName,
      connectorType,
      config: activeConfig,
    });
    if (validationErr) {
      setFormError(validationErr);
      return;
    }

    try {
      const saved =
        mode === "create"
          ? await createMutation.mutateAsync({
              id: trimmedId,
              name: trimmedName,
              connector_type: connectorType,
              connector_config_json: activeConfig,
              broad_portal: broadPortal,
              requires_leetcode: requiresLeetcode,
              enabled,
            })
          : await updateMutation.mutateAsync({
              companyId: initialCompany!.id,
              payload: {
                name: trimmedName,
                connector_type: connectorType,
                connector_config_json: activeConfig,
                broad_portal: broadPortal,
                requires_leetcode: requiresLeetcode,
                enabled,
              },
            });
      onSaved?.(saved);
      onClose();
    } catch (err) {
      setFormError(
        err instanceof ApiError
          ? err.detail
          : "Failed to save company configuration.",
      );
    }
  };

  const workdayInstance = getStringConfigValue(config, "wd_instance", "wd5");
  const workdayInstanceOptions = WORKDAY_INSTANCE_PRESETS.includes(
    workdayInstance as (typeof WORKDAY_INSTANCE_PRESETS)[number],
  )
    ? [...WORKDAY_INSTANCE_PRESETS]
    : [workdayInstance, ...WORKDAY_INSTANCE_PRESETS];

  const idIsValid = companyId.length === 0 || COMPANY_ID_PATTERN.test(companyId);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="company-form-modal-title"
      onClick={onClose}
    >
      <div
        className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-slate-800 bg-[#0f172a] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <div>
            <h2
              id="company-form-modal-title"
              className="text-base font-semibold text-slate-100"
            >
              {mode === "create" ? "Add ATS Company Portal" : `Edit ${initialCompany?.name}`}
            </h2>
            <p className="text-xs text-slate-400">
              Configure a supported public ATS portal and test connectivity before saving.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close company dialog"
            className="rounded-md p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="flex-1 space-y-5 overflow-y-auto p-5">
          {/* Quick Paste Career URL Auto-Fill */}
          <div className="space-y-2 rounded-lg border border-slate-800 bg-[#090d16] p-3.5">
            <label
              htmlFor="company-career-url"
              className="flex items-center gap-1.5 text-xs font-semibold text-slate-200"
            >
              <Link2 className="h-3.5 w-3.5 text-emerald-400" />
              Quick Paste Career URL
            </label>
            <div className="flex gap-2">
              <input
                id="company-career-url"
                aria-label="Career portal URL"
                type="url"
                value={careerUrl}
                onChange={(e) => {
                  setCareerUrl(e.target.value);
                  setUrlError(null);
                  setUrlNotice(null);
                }}
                placeholder="https://boards.greenhouse.io/stripe or https://nvidia.wd5.myworkdayjobs.com/en-US/..."
                className="min-w-0 flex-1 rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-emerald-500/60 focus:outline-none"
              />
              <button
                type="button"
                disabled={parseUrlMutation.isPending}
                onClick={() => void handleAutoFill()}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/25 disabled:opacity-50"
              >
                {parseUrlMutation.isPending && (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                )}
                Auto-Fill
              </button>
            </div>
            {urlNotice && (
              <p className="text-xs text-emerald-400">{urlNotice}</p>
            )}
            {urlError && (
              <p role="alert" className="text-xs text-rose-400">
                {urlError}
              </p>
            )}
          </div>

          {/* Core Identity Fields */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="company-name"
                className="block text-xs font-medium text-slate-300"
              >
                Company Name
              </label>
              <input
                id="company-name"
                type="text"
                required
                value={name}
                onChange={(e) => handleNameChange(e.target.value)}
                placeholder="Stripe"
                className="mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="company-id"
                className="block text-xs font-medium text-slate-300"
              >
                Company ID Slug
              </label>
              <input
                id="company-id"
                type="text"
                required
                disabled={mode === "edit"}
                value={companyId}
                onChange={(e) => handleIdChange(e.target.value)}
                placeholder="stripe"
                className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
              />
              {mode === "edit" ? (
                <p className="mt-1 text-[11px] text-slate-500">
                  ID cannot be changed after creation.
                </p>
              ) : !idIsValid ? (
                <p className="mt-1 text-[11px] text-rose-400">
                  Use lowercase letters, digits, hyphens, or underscores starting with a letter or digit.
                </p>
              ) : null}
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="sm:col-span-2 lg:col-span-1">
              <label
                htmlFor="company-connector-type"
                className="block text-xs font-medium text-slate-300"
              >
                Connector Type
              </label>
              <select
                id="company-connector-type"
                value={connectorType}
                onChange={(e) => handleConnectorTypeChange(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
              >
                {CONNECTOR_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-end">
              <button
                type="button"
                role="switch"
                aria-checked={broadPortal}
                aria-label="Broad Portal"
                onClick={() => setBroadPortal((prev) => !prev)}
                className={`flex w-full items-center justify-between rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                  broadPortal
                    ? "border-amber-500/40 bg-amber-500/15 text-amber-200"
                    : "border-slate-800 bg-[#090d16] text-slate-400"
                }`}
              >
                <span>Broad Portal</span>
                <span>{broadPortal ? "Yes" : "No"}</span>
              </button>
            </div>

            <div className="flex items-end">
              <button
                type="button"
                role="switch"
                aria-checked={requiresLeetcode}
                aria-label="LeetCode Interviews"
                onClick={() => setRequiresLeetcode((prev) => !prev)}
                className={`flex w-full items-center justify-between rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                  requiresLeetcode
                    ? "border-violet-500/40 bg-violet-500/15 text-violet-200"
                    : "border-slate-800 bg-[#090d16] text-slate-400"
                }`}
              >
                <span>LeetCode Interviews</span>
                <span>{requiresLeetcode ? "Yes" : "No"}</span>
              </button>
            </div>

            <div className="flex items-end">
              <button
                type="button"
                role="switch"
                aria-checked={enabled}
                aria-label="Portal Enabled"
                onClick={() => setEnabled((prev) => !prev)}
                className={`flex w-full items-center justify-between rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                  enabled
                    ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200"
                    : "border-slate-800 bg-[#090d16] text-slate-400"
                }`}
              >
                <span>Enabled</span>
                <span>{enabled ? "On" : "Off"}</span>
              </button>
            </div>
          </div>

          {/* Connector Config Section (Guided Form + Advanced JSON Toggle) */}
          <div className="space-y-3 rounded-lg border border-slate-800 bg-[#090d16] p-4">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-slate-200">
                Connector Configuration
              </span>
              <button
                type="button"
                aria-pressed={advancedJsonMode}
                onClick={handleToggleAdvancedJson}
                className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition ${
                  advancedJsonMode
                    ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200"
                    : "border-slate-700 bg-slate-900 text-slate-300 hover:border-slate-600"
                }`}
              >
                <Code2 className="h-3.5 w-3.5" />
                Advanced JSON
              </button>
            </div>

            {advancedJsonMode ? (
              <div>
                <label
                  htmlFor="company-advanced-json"
                  className="block text-xs font-medium text-slate-400"
                >
                  Connector Config JSON
                </label>
                <textarea
                  id="company-advanced-json"
                  aria-label="Connector config JSON"
                  rows={6}
                  value={jsonText}
                  onChange={(e) => handleJsonTextChange(e.target.value)}
                  className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] p-3 text-xs text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                />
                {jsonError && (
                  <p role="alert" className="mt-1 text-xs text-rose-400">
                    {jsonError}
                  </p>
                )}
              </div>
            ) : (
              <GuidedConnectorFields
                connectorType={connectorType}
                config={config}
                workdayInstance={workdayInstance}
                workdayInstanceOptions={workdayInstanceOptions}
                appleQueriesText={appleQueriesText}
                onUpdateField={updateGuidedField}
                onAppleQueriesChange={(raw) => {
                  setAppleQueriesText(raw);
                  updateGuidedField({ queries: parseCommaSeparatedQueries(raw) });
                }}
              />
            )}
          </div>

          {/* Pre-save Test Connection Status */}
          {testResult && (
            <div
              role="status"
              className={`flex items-start gap-2 rounded-lg border px-3.5 py-2.5 text-xs ${
                testResult.ok
                  ? "border-emerald-500/40 bg-emerald-950/40 text-emerald-200"
                  : "border-rose-500/40 bg-rose-950/40 text-rose-200"
              }`}
            >
              {testResult.ok ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              ) : (
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
              )}
              <div>
                <div className="font-semibold">
                  {testResult.ok
                    ? `Connection OK (${testResult.sample_count} sample postings)`
                    : "Connection test failed"}
                </div>
                {testResult.note && (
                  <div className="mt-0.5 opacity-90">{testResult.note}</div>
                )}
                {testResult.error && (
                  <div className="mt-0.5 text-rose-300">{testResult.error}</div>
                )}
              </div>
            </div>
          )}

          {testError && (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3.5 py-2.5 text-xs text-rose-200"
            >
              {testError}
            </div>
          )}

          {formError && (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3.5 py-2.5 text-xs text-rose-200"
            >
              {formError}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 pt-4">
            <button
              type="button"
              disabled={testMutation.isPending || Boolean(jsonError)}
              onClick={() => void handleTestConnection()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3.5 py-2 text-xs font-medium text-slate-100 transition hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {testMutation.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <PlugZap className="h-3.5 w-3.5 text-emerald-400" />
              )}
              {testMutation.isPending ? "Testing..." : "Test Connection"}
            </button>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={isSaving}
                onClick={onClose}
                className="rounded-lg border border-slate-800 bg-[#090d16] px-3.5 py-2 text-xs font-medium text-slate-300 transition hover:border-slate-700 hover:text-slate-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isSaving || Boolean(jsonError)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isSaving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {mode === "create"
                  ? isSaving
                    ? "Adding..."
                    : "Save Company"
                  : isSaving
                    ? "Saving..."
                    : "Save Changes"}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}

interface GuidedConnectorFieldsProps {
  connectorType: ConnectorType;
  config: Record<string, unknown>;
  workdayInstance: string;
  workdayInstanceOptions: string[];
  appleQueriesText: string;
  onUpdateField: (updates: Record<string, unknown>) => void;
  onAppleQueriesChange: (raw: string) => void;
}

function GuidedConnectorFields({
  connectorType,
  config,
  workdayInstance,
  workdayInstanceOptions,
  appleQueriesText,
  onUpdateField,
  onAppleQueriesChange,
}: GuidedConnectorFieldsProps) {
  switch (connectorType) {
    case "greenhouse":
      return (
        <div>
          <label
            htmlFor="field-gh-board-token"
            className="block text-xs font-medium text-slate-300"
          >
            Board Token
          </label>
          <input
            id="field-gh-board-token"
            type="text"
            value={getStringConfigValue(config, "board_token")}
            onChange={(e) => onUpdateField({ board_token: e.target.value })}
            placeholder="cloudflare"
            className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
          />
        </div>
      );

    case "lever":
      return (
        <div>
          <label
            htmlFor="field-lever-site"
            className="block text-xs font-medium text-slate-300"
          >
            Site
          </label>
          <input
            id="field-lever-site"
            type="text"
            value={getStringConfigValue(config, "site")}
            onChange={(e) => onUpdateField({ site: e.target.value })}
            placeholder="palantir"
            className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
          />
        </div>
      );

    case "ashby":
      return (
        <div>
          <label
            htmlFor="field-ashby-board-name"
            className="block text-xs font-medium text-slate-300"
          >
            Job Board Name
          </label>
          <input
            id="field-ashby-board-name"
            type="text"
            value={getStringConfigValue(config, "job_board_name")}
            onChange={(e) => onUpdateField({ job_board_name: e.target.value })}
            placeholder="anthropic"
            className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
          />
        </div>
      );

    case "smartrecruiters":
      return (
        <div>
          <label
            htmlFor="field-sr-company-identifier"
            className="block text-xs font-medium text-slate-300"
          >
            Company Identifier
          </label>
          <input
            id="field-sr-company-identifier"
            type="text"
            value={getStringConfigValue(config, "company_identifier")}
            onChange={(e) =>
              onUpdateField({ company_identifier: e.target.value })
            }
            placeholder="AristaNetworks"
            className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
          />
        </div>
      );

    case "workday":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label
              htmlFor="field-wd-tenant"
              className="block text-xs font-medium text-slate-300"
            >
              Tenant
            </label>
            <input
              id="field-wd-tenant"
              type="text"
              value={getStringConfigValue(config, "tenant")}
              onChange={(e) => onUpdateField({ tenant: e.target.value })}
              placeholder="nvidia"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-wd-instance"
              className="block text-xs font-medium text-slate-300"
            >
              Workday Instance
            </label>
            <select
              id="field-wd-instance"
              value={workdayInstance}
              onChange={(e) => onUpdateField({ wd_instance: e.target.value })}
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            >
              {workdayInstanceOptions.map((inst) => (
                <option key={inst} value={inst}>
                  {inst}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="field-wd-site"
              className="block text-xs font-medium text-slate-300"
            >
              Site
            </label>
            <input
              id="field-wd-site"
              type="text"
              value={getStringConfigValue(config, "site")}
              onChange={(e) => onUpdateField({ site: e.target.value })}
              placeholder="NVIDIAExternalCareerSite"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2">
            <label
              htmlFor="field-wd-host"
              className="block text-xs font-medium text-slate-300"
            >
              Portal Host (optional)
            </label>
            <input
              id="field-wd-host"
              type="text"
              value={getStringConfigValue(config, "host")}
              onChange={(e) => onUpdateField({ host: e.target.value })}
              placeholder="wd5.myworkdaysite.com"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
            <p className="mt-1 text-[11px] text-slate-500">
              Use only for myworkdaysite.com portals or a custom Workday host.
            </p>
          </div>

          <div>
            <label
              htmlFor="field-wd-search-text"
              className="block text-xs font-medium text-slate-300"
            >
              Search Text
            </label>
            <input
              id="field-wd-search-text"
              type="text"
              value={getStringConfigValue(config, "search_text")}
              onChange={(e) => onUpdateField({ search_text: e.target.value })}
              placeholder="networking systems"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-wd-limit"
              className="block text-xs font-medium text-slate-300"
            >
              Limit
            </label>
            <input
              id="field-wd-limit"
              type="number"
              min={1}
              max={20}
              value={getNumberConfigValue(config, "limit", 20)}
              onChange={(e) =>
                onUpdateField({
                  limit: Math.min(20, Math.max(1, Number(e.target.value) || 20)),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
            <p className="mt-1 text-[11px] text-slate-500">
              Max 20 (Workday API ceiling)
            </p>
          </div>

          <div>
            <label
              htmlFor="field-wd-max-pages"
              className="block text-xs font-medium text-slate-300"
            >
              Max Pages
            </label>
            <input
              id="field-wd-max-pages"
              type="number"
              min={1}
              max={10}
              value={getNumberConfigValue(config, "max_pages", 5)}
              onChange={(e) =>
                onUpdateField({
                  max_pages: Math.min(10, Math.max(1, Number(e.target.value) || 5)),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
            <p className="mt-1 text-[11px] text-slate-500">
              Recommended 5–8 (max 10)
            </p>
          </div>
        </div>
      );

    case "apple":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label
              htmlFor="field-apple-locale"
              className="block text-xs font-medium text-slate-300"
            >
              Locale
            </label>
            <input
              id="field-apple-locale"
              type="text"
              value={getStringConfigValue(config, "locale", "en-us")}
              onChange={(e) => onUpdateField({ locale: e.target.value })}
              placeholder="en-us"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-apple-max-pages"
              className="block text-xs font-medium text-slate-300"
            >
              Max Pages
            </label>
            <input
              id="field-apple-max-pages"
              type="number"
              min={1}
              max={20}
              value={getNumberConfigValue(config, "max_pages", 3)}
              onChange={(e) =>
                onUpdateField({
                  max_pages: Math.max(1, Number(e.target.value) || 3),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2">
            <label
              htmlFor="field-apple-queries"
              className="block text-xs font-medium text-slate-300"
            >
              Queries (comma-separated)
            </label>
            <input
              id="field-apple-queries"
              type="text"
              value={appleQueriesText}
              onChange={(e) => onAppleQueriesChange(e.target.value)}
              placeholder="systems, networking"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>
        </div>
      );

    case "oracle_recruiting":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label
              htmlFor="field-orc-host"
              className="block text-xs font-medium text-slate-300"
            >
              Portal Host
            </label>
            <input
              id="field-orc-host"
              type="text"
              value={getStringConfigValue(config, "host")}
              onChange={(e) => onUpdateField({ host: e.target.value })}
              placeholder="fa-extu-saasfaprod1.fa.ocs.oraclecloud.com"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-orc-site-number"
              className="block text-xs font-medium text-slate-300"
            >
              Site Number
            </label>
            <input
              id="field-orc-site-number"
              type="text"
              value={getStringConfigValue(config, "site_number")}
              onChange={(e) => onUpdateField({ site_number: e.target.value })}
              placeholder="CX_1"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-orc-search-text"
              className="block text-xs font-medium text-slate-300"
            >
              Search Text
            </label>
            <input
              id="field-orc-search-text"
              type="text"
              value={getStringConfigValue(config, "search_text")}
              onChange={(e) => onUpdateField({ search_text: e.target.value })}
              placeholder="networking systems"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-orc-limit"
              className="block text-xs font-medium text-slate-300"
            >
              Limit
            </label>
            <input
              id="field-orc-limit"
              type="number"
              min={1}
              max={100}
              value={getNumberConfigValue(config, "limit", 100)}
              onChange={(e) =>
                onUpdateField({
                  limit: Math.min(100, Math.max(1, Number(e.target.value) || 100)),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-orc-max-pages"
              className="block text-xs font-medium text-slate-300"
            >
              Max Pages
            </label>
            <input
              id="field-orc-max-pages"
              type="number"
              min={1}
              max={10}
              value={getNumberConfigValue(config, "max_pages", 5)}
              onChange={(e) =>
                onUpdateField({
                  max_pages: Math.min(10, Math.max(1, Number(e.target.value) || 5)),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>
        </div>
      );

    case "eightfold":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label
              htmlFor="field-ef-host"
              className="block text-xs font-medium text-slate-300"
            >
              Portal Host
            </label>
            <input
              id="field-ef-host"
              type="text"
              value={getStringConfigValue(config, "host")}
              onChange={(e) => onUpdateField({ host: e.target.value })}
              placeholder="apply.careers.microsoft.com"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-ef-domain"
              className="block text-xs font-medium text-slate-300"
            >
              Domain
            </label>
            <input
              id="field-ef-domain"
              type="text"
              value={getStringConfigValue(config, "domain")}
              onChange={(e) => onUpdateField({ domain: e.target.value })}
              placeholder="microsoft.com"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-ef-api-mode"
              className="block text-xs font-medium text-slate-300"
            >
              API Mode (optional)
            </label>
            <select
              id="field-ef-api-mode"
              value={getStringConfigValue(config, "api_mode", "pcsx") || "pcsx"}
              onChange={(e) =>
                onUpdateField({
                  api_mode: e.target.value === "apply_v2" ? "apply_v2" : "pcsx",
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            >
              <option value="pcsx">pcsx (default)</option>
              <option value="apply_v2">apply_v2 (legacy)</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="field-ef-location"
              className="block text-xs font-medium text-slate-300"
            >
              Location
            </label>
            <input
              id="field-ef-location"
              type="text"
              value={getStringConfigValue(config, "location")}
              onChange={(e) => onUpdateField({ location: e.target.value })}
              placeholder="Canada"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-ef-search-text"
              className="block text-xs font-medium text-slate-300"
            >
              Search Text
            </label>
            <input
              id="field-ef-search-text"
              type="text"
              value={getStringConfigValue(config, "search_text")}
              onChange={(e) => onUpdateField({ search_text: e.target.value })}
              placeholder="networking systems"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-ef-max-pages"
              className="block text-xs font-medium text-slate-300"
            >
              Max Pages
            </label>
            <input
              id="field-ef-max-pages"
              type="number"
              min={1}
              max={20}
              value={getNumberConfigValue(config, "max_pages", 5)}
              onChange={(e) =>
                onUpdateField({
                  max_pages: Math.max(1, Number(e.target.value) || 5),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>
        </div>
      );

    case "amazon":
      return (
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="sm:col-span-3">
            <label
              htmlFor="field-amazon-query"
              className="block text-xs font-medium text-slate-300"
            >
              Query
            </label>
            <input
              id="field-amazon-query"
              type="text"
              value={getStringConfigValue(config, "query")}
              onChange={(e) => onUpdateField({ query: e.target.value })}
              placeholder="systems software engineer"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-amazon-max-pages"
              className="block text-xs font-medium text-slate-300"
            >
              Max Pages
            </label>
            <input
              id="field-amazon-max-pages"
              type="number"
              min={1}
              max={20}
              value={getNumberConfigValue(config, "max_pages", 3)}
              onChange={(e) =>
                onUpdateField({
                  max_pages: Math.max(1, Number(e.target.value) || 3),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2">
            <label
              htmlFor="field-amazon-result-limit"
              className="block text-xs font-medium text-slate-300"
            >
              Result Limit
            </label>
            <input
              id="field-amazon-result-limit"
              type="number"
              min={1}
              max={200}
              value={getNumberConfigValue(config, "result_limit", 100)}
              onChange={(e) =>
                onUpdateField({
                  result_limit: Math.max(1, Number(e.target.value) || 100),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>
        </div>
      );

    case "rippling":
      return (
        <div>
          <label
            htmlFor="field-rippling-slug"
            className="block text-xs font-medium text-slate-300"
          >
            Board Slug
          </label>
          <input
            id="field-rippling-slug"
            type="text"
            value={getStringConfigValue(config, "slug")}
            onChange={(e) => onUpdateField({ slug: e.target.value })}
            placeholder="todyl-inc"
            className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
          />
        </div>
      );

    case "comeet":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label
              htmlFor="field-comeet-uid"
              className="block text-xs font-medium text-slate-300"
            >
              Company UID
            </label>
            <input
              id="field-comeet-uid"
              type="text"
              value={getStringConfigValue(config, "company_uid")}
              onChange={(e) => onUpdateField({ company_uid: e.target.value })}
              placeholder="72.006"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-comeet-token"
              className="block text-xs font-medium text-slate-300"
            >
              Public Board Token
            </label>
            <input
              id="field-comeet-token"
              type="text"
              value={getStringConfigValue(config, "token")}
              onChange={(e) => onUpdateField({ token: e.target.value })}
              placeholder="Public widget token"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>
        </div>
      );

    case "ukg_pro":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label
              htmlFor="field-ukg-host"
              className="block text-xs font-medium text-slate-300"
            >
              Portal Host
            </label>
            <input
              id="field-ukg-host"
              type="text"
              value={getStringConfigValue(config, "host")}
              onChange={(e) => onUpdateField({ host: e.target.value })}
              placeholder="recruiting2.ultipro.com"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-ukg-tenant"
              className="block text-xs font-medium text-slate-300"
            >
              Tenant
            </label>
            <input
              id="field-ukg-tenant"
              type="text"
              value={getStringConfigValue(config, "tenant")}
              onChange={(e) => onUpdateField({ tenant: e.target.value })}
              placeholder="PRO1053PROC"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-ukg-board-id"
              className="block text-xs font-medium text-slate-300"
            >
              Board ID
            </label>
            <input
              id="field-ukg-board-id"
              type="text"
              value={getStringConfigValue(config, "board_id")}
              onChange={(e) => onUpdateField({ board_id: e.target.value })}
              placeholder="d6eed263-4950-420d-b9f8-5b1a441c931e"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2">
            <label
              htmlFor="field-ukg-search-text"
              className="block text-xs font-medium text-slate-300"
            >
              Search Text
            </label>
            <input
              id="field-ukg-search-text"
              type="text"
              value={getStringConfigValue(config, "search_text")}
              onChange={(e) => onUpdateField({ search_text: e.target.value })}
              placeholder="software engineer"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-ukg-limit"
              className="block text-xs font-medium text-slate-300"
            >
              Limit
            </label>
            <input
              id="field-ukg-limit"
              type="number"
              min={1}
              max={100}
              value={getNumberConfigValue(config, "limit", 50)}
              onChange={(e) =>
                onUpdateField({
                  limit: Math.min(100, Math.max(1, Number(e.target.value) || 50)),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-ukg-max-pages"
              className="block text-xs font-medium text-slate-300"
            >
              Max Pages
            </label>
            <input
              id="field-ukg-max-pages"
              type="number"
              min={1}
              max={20}
              value={getNumberConfigValue(config, "max_pages", 5)}
              onChange={(e) =>
                onUpdateField({
                  max_pages: Math.max(1, Number(e.target.value) || 5),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>
        </div>
      );

    case "google_careers":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label
              htmlFor="field-google-query"
              className="block text-xs font-medium text-slate-300"
            >
              Query (optional)
            </label>
            <input
              id="field-google-query"
              type="text"
              value={getStringConfigValue(config, "query")}
              onChange={(e) => onUpdateField({ query: e.target.value })}
              placeholder="kernel networking"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-google-employer"
              className="block text-xs font-medium text-slate-300"
            >
              Employer (optional)
            </label>
            <input
              id="field-google-employer"
              type="text"
              value={getStringConfigValue(config, "employer")}
              onChange={(e) => onUpdateField({ employer: e.target.value })}
              placeholder="Google or DeepMind"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-google-max-jobs"
              className="block text-xs font-medium text-slate-300"
            >
              Max Jobs
            </label>
            <input
              id="field-google-max-jobs"
              type="number"
              min={1}
              max={5000}
              value={getNumberConfigValue(config, "max_jobs", 500)}
              onChange={(e) =>
                onUpdateField({
                  max_jobs: Math.max(1, Number(e.target.value) || 500),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-google-feed-url"
              className="block text-xs font-medium text-slate-300"
            >
              Feed URL (optional)
            </label>
            <input
              id="field-google-feed-url"
              type="text"
              value={getStringConfigValue(config, "feed_url")}
              onChange={(e) => onUpdateField({ feed_url: e.target.value })}
              placeholder="https://www.google.com/about/careers/applications/jobs/feed.xml"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>
        </div>
      );

    case "serpapi_google_jobs":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-2 text-xs text-slate-300 sm:col-span-2">
            Set <code className="font-mono-tabular text-emerald-300">OUTWALL_SERPAPI_API_KEY</code> in{" "}
            <code className="font-mono-tabular text-slate-200">.env</code> (never stored in SQLite or
            connector config). Free tier is 250 searches/month; default{" "}
            <code className="font-mono-tabular">max_pages: 1</code> and{" "}
            <code className="font-mono-tabular">min_refresh_hours: 24</code> protect quota.
          </div>

          <div className="sm:col-span-2">
            <label
              htmlFor="field-serpapi-query"
              className="block text-xs font-medium text-slate-300"
            >
              Query
            </label>
            <input
              id="field-serpapi-query"
              type="text"
              value={getStringConfigValue(config, "query")}
              onChange={(e) => onUpdateField({ query: e.target.value })}
              placeholder="AMD software engineer"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2">
            <label
              htmlFor="field-serpapi-company-match"
              className="block text-xs font-medium text-slate-300"
            >
              Company Match
            </label>
            <input
              id="field-serpapi-company-match"
              type="text"
              value={getStringConfigValue(config, "company_match")}
              onChange={(e) => onUpdateField({ company_match: e.target.value })}
              placeholder="AMD, Advanced Micro Devices"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-serpapi-location"
              className="block text-xs font-medium text-slate-300"
            >
              Location
            </label>
            <input
              id="field-serpapi-location"
              type="text"
              value={getStringConfigValue(config, "location")}
              onChange={(e) => onUpdateField({ location: e.target.value })}
              placeholder="United States"
              className="mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-serpapi-chips"
              className="block text-xs font-medium text-slate-300"
            >
              Chips Filter
            </label>
            <input
              id="field-serpapi-chips"
              type="text"
              value={getStringConfigValue(config, "chips")}
              onChange={(e) => onUpdateField({ chips: e.target.value })}
              placeholder="date_posted:week"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-serpapi-gl"
              className="block text-xs font-medium text-slate-300"
            >
              Country Code (gl)
            </label>
            <input
              id="field-serpapi-gl"
              type="text"
              value={getStringConfigValue(config, "gl")}
              onChange={(e) => onUpdateField({ gl: e.target.value })}
              placeholder="us"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-serpapi-hl"
              className="block text-xs font-medium text-slate-300"
            >
              Language (hl)
            </label>
            <input
              id="field-serpapi-hl"
              type="text"
              value={getStringConfigValue(config, "hl")}
              onChange={(e) => onUpdateField({ hl: e.target.value })}
              placeholder="en"
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-serpapi-max-pages"
              className="block text-xs font-medium text-slate-300"
            >
              Max Pages
            </label>
            <input
              id="field-serpapi-max-pages"
              type="number"
              min={1}
              max={10}
              value={getNumberConfigValue(config, "max_pages", 1)}
              onChange={(e) =>
                onUpdateField({
                  max_pages: Math.min(10, Math.max(1, Number(e.target.value) || 1)),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="field-serpapi-min-refresh-hours"
              className="block text-xs font-medium text-slate-300"
            >
              Min Refresh Hours
            </label>
            <input
              id="field-serpapi-min-refresh-hours"
              type="number"
              min={0}
              max={720}
              value={getNumberConfigValue(config, "min_refresh_hours", 24)}
              onChange={(e) =>
                onUpdateField({
                  min_refresh_hours: Math.min(
                    720,
                    Math.max(0, Number(e.target.value) || 0),
                  ),
                })
              }
              className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#0f172a] px-3 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
            />
          </div>
        </div>
      );
  }
}
