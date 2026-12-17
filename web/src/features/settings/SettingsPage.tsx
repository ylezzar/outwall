import {
  Bell,
  CheckCircle2,
  Clock,
  Cpu,
  Save,
  Send,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import {
  useCompanies,
  useSchedule,
  useScoringQueue,
  useSendTestNotification,
  useUpdateSchedule,
} from "../../api/queries";
import type { TestNotificationResponse } from "../../api/types";

const CRON_PRESETS = [
  { label: "Daily 8:00 AM", value: "0 8 * * *" },
  { label: "Weekdays 8:30 AM", value: "30 8 * * 1-5" },
  { label: "Every 6 hours", value: "0 */6 * * *" },
];

const COMMON_TIMEZONES = [
  "America/Toronto",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "America/Vancouver",
  "UTC",
  "Europe/London",
];

function formatDateTime(
  iso: string | null | undefined,
  timeZone?: string | null,
): string {
  if (!iso) return "Not scheduled";
  const normalized =
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(iso)
      ? `${iso}Z`
      : iso;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return iso;
  if (timeZone) {
    try {
      return date.toLocaleString(undefined, {
        timeZone,
        timeZoneName: "short",
      });
    } catch {
      // Fallback to browser local formatting if timezone is invalid
    }
  }
  return date.toLocaleString();
}

export function SettingsPage() {
  const scheduleQuery = useSchedule();
  const companiesQuery = useCompanies();
  const queueQuery = useScoringQueue();
  const updateScheduleMutation = useUpdateSchedule();
  const testNotifyMutation = useSendTestNotification();

  const [enabled, setEnabled] = useState(false);
  const [cronExpression, setCronExpression] = useState("0 8 * * *");
  const [timezone, setTimezone] = useState("America/Toronto");
  const [scopeAll, setScopeAll] = useState(true);
  const [companyIds, setCompanyIds] = useState<string[]>([]);
  const [maxBatch, setMaxBatch] = useState(50);
  const [autoScore, setAutoScore] = useState(true);
  const [notifyEnabled, setNotifyEnabled] = useState(true);
  const [notifyMinFlare, setNotifyMinFlare] = useState<"green" | "amber">("green");
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const [savedScheduleSnapshot, setSavedScheduleSnapshot] = useState<{
    next_run_at: string | null;
    timezone: string;
  } | null>(null);
  const [testResult, setTestResult] = useState<TestNotificationResponse | null>(null);

  useEffect(() => {
    const sched = scheduleQuery.data;
    if (!sched) return;
    setEnabled(sched.enabled);
    setCronExpression(sched.cron_expression);
    setTimezone(sched.timezone);
    if (sched.company_ids && sched.company_ids.length > 0) {
      setScopeAll(false);
      setCompanyIds(sched.company_ids);
    } else {
      setScopeAll(true);
      setCompanyIds([]);
    }
    setMaxBatch(sched.max_batch);
    setAutoScore(sched.auto_score);
    setNotifyEnabled(sched.notify_enabled);
    setNotifyMinFlare(sched.notify_min_flare === "amber" ? "amber" : "green");
  }, [scheduleQuery.data]);

  const toggleCompany = (id: string) => {
    setCompanyIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  };

  const handleSave = async (event: React.FormEvent) => {
    event.preventDefault();
    setErrorBanner(null);
    setSaveSuccess(false);
    try {
      const saved = await updateScheduleMutation.mutateAsync({
        enabled,
        cron_expression: cronExpression.trim(),
        timezone: timezone.trim(),
        company_ids: scopeAll ? null : companyIds.length > 0 ? companyIds : null,
        max_batch: Math.max(1, Math.min(500, Number(maxBatch) || 50)),
        auto_score: autoScore,
        notify_enabled: notifyEnabled,
        notify_min_flare: notifyMinFlare,
      });
      setSavedScheduleSnapshot({
        next_run_at: saved.next_run_at ?? null,
        timezone: saved.timezone,
      });
      setSaveSuccess(true);
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.detail : "Failed to save schedule settings.",
      );
    }
  };

  const handleTestNotification = async () => {
    setErrorBanner(null);
    setTestResult(null);
    try {
      const res = await testNotifyMutation.mutateAsync();
      setTestResult(res);
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.detail : "Failed to send test notification.",
      );
    }
  };

  const schedule = scheduleQuery.data;
  const companies = companiesQuery.data ?? [];
  const queue = queueQuery.data;

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-5 lg:p-8">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-slate-100">
          Automation & Settings
        </h1>
        <p className="mt-0.5 text-sm text-slate-400">
          Configure recurring local-timezone expeditions, digest alert channels, and inspect background scoring resilience.
        </p>
      </div>

      {errorBanner && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/40 bg-rose-950/50 px-4 py-3 text-sm text-rose-200"
        >
          {errorBanner}
        </div>
      )}

      {saveSuccess && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          Schedule saved. Next run:{" "}
          <span className="font-mono-tabular font-medium">
            {formatDateTime(
              savedScheduleSnapshot?.next_run_at ?? schedule?.next_run_at,
              savedScheduleSnapshot?.timezone ?? schedule?.timezone,
            )}
          </span>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-5">
        {/* Recurring Expedition Schedule */}
        <form
          onSubmit={(e) => void handleSave(e)}
          className="space-y-4 rounded-xl border border-slate-800 bg-[#0f172a] p-5 lg:col-span-3"
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Clock className="h-4 w-4 text-emerald-400" />
              <h2 className="text-sm font-semibold text-slate-100">
                Recurring Expedition Schedule
              </h2>
            </div>
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-200">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
                className="h-4 w-4 rounded border-slate-700 bg-slate-900 accent-emerald-500"
              />
              Enable Schedule
            </label>
          </div>

          <div>
            <span className="block text-xs font-medium text-slate-400">
              Quick Presets
            </span>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {CRON_PRESETS.map((preset) => (
                <button
                  key={preset.value}
                  type="button"
                  onClick={() => setCronExpression(preset.value)}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                    cronExpression === preset.value
                      ? "bg-emerald-500/20 text-emerald-200 ring-1 ring-emerald-500/40"
                      : "border border-slate-800 bg-[#090d16] text-slate-300 hover:border-slate-700"
                  }`}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor="schedule-cron"
                className="block text-xs font-medium text-slate-300"
              >
                Cron Expression (5-field)
              </label>
              <input
                id="schedule-cron"
                type="text"
                value={cronExpression}
                onChange={(e) => setCronExpression(e.target.value)}
                placeholder="0 8 * * *"
                className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="schedule-timezone"
                className="block text-xs font-medium text-slate-300"
              >
                IANA Timezone
              </label>
              <input
                id="schedule-timezone"
                list="common-iana-timezones"
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
                placeholder="America/Toronto"
                className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
              />
              <datalist id="common-iana-timezones">
                {COMMON_TIMEZONES.map((tz) => (
                  <option key={tz} value={tz} />
                ))}
              </datalist>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor="schedule-max-batch"
                className="block text-xs font-medium text-slate-300"
              >
                Max Detail Fetches per Run
              </label>
              <input
                id="schedule-max-batch"
                type="number"
                min={1}
                max={500}
                value={maxBatch}
                onChange={(e) => setMaxBatch(Number(e.target.value))}
                className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="schedule-notify-threshold"
                className="block text-xs font-medium text-slate-300"
              >
                Alert Threshold
              </label>
              <select
                id="schedule-notify-threshold"
                value={notifyMinFlare}
                onChange={(e) =>
                  setNotifyMinFlare(e.target.value === "amber" ? "amber" : "green")
                }
                className="mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
              >
                <option value="green">Green Flares only</option>
                <option value="amber">Green + Amber Flares</option>
              </select>
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-300">
                Company Scope
              </span>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  onClick={() => setScopeAll(true)}
                  className={`rounded-md px-2.5 py-1 text-xs ${
                    scopeAll
                      ? "bg-slate-800 text-slate-100 ring-1 ring-slate-600"
                      : "border border-slate-800 bg-[#090d16] text-slate-400"
                  }`}
                >
                  All Enabled
                </button>
                <button
                  type="button"
                  onClick={() => setScopeAll(false)}
                  className={`rounded-md px-2.5 py-1 text-xs ${
                    !scopeAll
                      ? "bg-slate-800 text-slate-100 ring-1 ring-slate-600"
                      : "border border-slate-800 bg-[#090d16] text-slate-400"
                  }`}
                >
                  Selected ({companyIds.length})
                </button>
              </div>
            </div>
            {!scopeAll && (
              <div className="flex flex-wrap gap-1.5">
                {companies.map((c) => {
                  const active = companyIds.includes(c.id);
                  return (
                    <button
                      key={c.id}
                      type="button"
                      aria-pressed={active}
                      onClick={() => toggleCompany(c.id)}
                      className={`rounded-md px-2.5 py-1 text-xs transition ${
                        active
                          ? "bg-emerald-500/20 text-emerald-200 ring-1 ring-emerald-500/40"
                          : "border border-slate-800 bg-[#090d16] text-slate-300"
                      }`}
                    >
                      {c.name}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div className="flex flex-wrap gap-5 pt-1 text-xs text-slate-300">
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={autoScore}
                onChange={(e) => setAutoScore(e.target.checked)}
                className="h-4 w-4 rounded border-slate-700 bg-slate-900 accent-emerald-500"
              />
              Auto-score newly unseen jobs
            </label>
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={notifyEnabled}
                onChange={(e) => setNotifyEnabled(e.target.checked)}
                className="h-4 w-4 rounded border-slate-700 bg-slate-900 accent-emerald-500"
              />
              Send digest notifications
            </label>
          </div>

          {schedule && (
            <div className="grid gap-2 rounded-lg border border-slate-800 bg-[#090d16] p-3 text-xs text-slate-400 sm:grid-cols-2">
              <div>
                Next Run:{" "}
                <span className="font-mono-tabular text-slate-200">
                  {formatDateTime(schedule.next_run_at, schedule.timezone)}
                </span>
              </div>
              <div>
                Last Run:{" "}
                <span className="font-mono-tabular text-slate-200">
                  {schedule.last_run_at
                    ? `${formatDateTime(schedule.last_run_at, schedule.timezone)} (${schedule.last_status ?? "ok"})`
                    : "Never"}
                </span>
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={updateScheduleMutation.isPending}
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
          >
            <Save className="h-4 w-4" />
            {updateScheduleMutation.isPending ? "Saving..." : "Save Schedule"}
          </button>
        </form>

        {/* Right column: Notification Channels & Scoring Pipeline */}
        <div className="space-y-5 lg:col-span-2">
          <section className="space-y-3 rounded-xl border border-slate-800 bg-[#0f172a] p-5">
            <div className="flex items-center gap-2">
              <Bell className="h-4 w-4 text-amber-400" />
              <h2 className="text-sm font-semibold text-slate-100">
                Notification Channels (.env)
              </h2>
            </div>
            <p className="text-xs text-slate-400">
              Secrets and URLs stay exclusively in <code className="text-slate-300">.env</code>. Digests fire only once per job when new qualifying Flares land.
            </p>

            <div className="space-y-2 text-xs">
              {[
                {
                  label: "Webhook",
                  configured: schedule?.notification_channels.webhook_configured ?? false,
                },
                {
                  label: "ntfy",
                  configured: schedule?.notification_channels.ntfy_configured ?? false,
                },
                {
                  label: "Email (SMTP)",
                  configured: schedule?.notification_channels.email_configured ?? false,
                },
              ].map((ch) => (
                <div
                  key={ch.label}
                  className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2"
                >
                  <span className="font-medium text-slate-200">{ch.label}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                      ch.configured
                        ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30"
                        : "bg-slate-800 text-slate-400"
                    }`}
                  >
                    {ch.configured ? "Configured" : "Not configured"}
                  </span>
                </div>
              ))}
            </div>

            <button
              type="button"
              disabled={testNotifyMutation.isPending}
              onClick={() => void handleTestNotification()}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-100 transition hover:border-slate-600 hover:bg-slate-800 disabled:opacity-50"
            >
              <Send className="h-3.5 w-3.5" />
              {testNotifyMutation.isPending ? "Sending..." : "Send Test Notification"}
            </button>

            {testResult && (
              <div className="space-y-1.5 rounded-lg border border-slate-800 bg-[#090d16] p-3 text-xs">
                <div className="font-medium text-slate-200">
                  Sent {testResult.sent_count}/{testResult.configured_count} configured channel(s)
                </div>
                {(testResult.results ?? []).length === 0 ? (
                  <div className="text-slate-400">
                    No notification channels are configured in .env.
                  </div>
                ) : (
                  (testResult.results ?? []).map((r) => (
                    <div
                      key={r.channel}
                      className="flex items-start gap-1.5 text-slate-300"
                    >
                      {r.ok ? (
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                      ) : (
                        <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
                      )}
                      <span>
                        <strong className="capitalize">{r.channel}:</strong>{" "}
                        {r.ok ? r.detail : r.error}
                      </span>
                    </div>
                  ))
                )}
              </div>
            )}
          </section>

          <section className="space-y-3 rounded-xl border border-slate-800 bg-[#0f172a] p-5">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-emerald-400" />
              <h2 className="text-sm font-semibold text-slate-100">
                Scoring Pipeline & Fallback Chain
              </h2>
            </div>

            {queue ? (
              <div className="space-y-2 text-xs">
                <div className="flex items-center justify-between text-slate-400">
                  <span>RPM Pacing</span>
                  <span className="font-mono-tabular text-slate-200">
                    {queue.scoring_rpm} req/min
                  </span>
                </div>
                <div className="flex items-center justify-between text-slate-400">
                  <span>Worker Status</span>
                  <span className="font-mono-tabular capitalize text-slate-200">
                    {queue.status}
                  </span>
                </div>
                <div className="space-y-1.5 pt-1">
                  {(queue.fallback_chain ?? []).map((target, idx) => (
                    <div
                      key={`${target.provider}:${target.model}`}
                      className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#090d16] px-3 py-1.5"
                    >
                      <span className="font-mono-tabular text-slate-200">
                        {idx + 1}. {target.provider}:{target.model}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                          target.configured
                            ? "bg-emerald-500/15 text-emerald-300"
                            : "bg-slate-800 text-slate-400"
                        }`}
                      >
                        {target.configured ? "Ready" : target.reason ?? "Unavailable"}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="text-xs text-slate-400">Loading pipeline status...</div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
