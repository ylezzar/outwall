import { ArrowDown, ArrowUp, Plus, Save, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { useReplaceTerritories, useTerritories } from "../../api/queries";
import type { TerritoryUpsert } from "../../api/types";

interface TerritoryDraft extends TerritoryUpsert {
  patternsText: string;
  excludePatternsText: string;
}

function toDraft(t: TerritoryUpsert): TerritoryDraft {
  return {
    slug: t.slug,
    label: t.label,
    country: t.country,
    currency: t.currency,
    min_base_salary: t.min_base_salary,
    priority: t.priority,
    patterns_json: t.patterns_json ?? [],
    exclude_patterns_json: t.exclude_patterns_json ?? [],
    ambiguous_city_json: t.ambiguous_city_json ?? {},
    state_abbrev: t.state_abbrev ?? "",
    remote_only: t.remote_only ?? false,
    patternsText: (t.patterns_json ?? []).join("\n"),
    excludePatternsText: (t.exclude_patterns_json ?? []).join("\n"),
  };
}

function parseLineList(raw: string): string[] {
  return raw
    .split(/\r?\n/)
    .map((item) => item.trim())
    .filter(Boolean);
}

const REMOTE_CANADA_DRAFT: TerritoryUpsert = {
  slug: "remote_canada",
  label: "Remote - Canada",
  country: "CA",
  currency: "CAD",
  min_base_salary: 155000,
  priority: 7,
  patterns_json: [
    "canada",
    "british columbia",
    "alberta",
    "saskatchewan",
    "manitoba",
    "ontario",
    "quebec",
    "québec",
    "new brunswick",
    "nova scotia",
    "prince edward island",
    "newfoundland",
  ],
  exclude_patterns_json: [],
  ambiguous_city_json: {},
  state_abbrev: "",
  remote_only: true,
};

const REMOTE_US_DRAFT: TerritoryUpsert = {
  slug: "remote_us",
  label: "Remote - US",
  country: "US",
  currency: "USD",
  min_base_salary: 165000,
  priority: 8,
  patterns_json: ["united states", "usa", "u.s.a.", "u.s.", "us"],
  exclude_patterns_json: [],
  ambiguous_city_json: {},
  state_abbrev: "",
  remote_only: true,
};

export function TerritoriesPage() {
  const territoriesQuery = useTerritories();
  const replaceMutation = useReplaceTerritories();

  const [drafts, setDrafts] = useState<TerritoryDraft[]>([]);
  const [dirty, setDirty] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  useEffect(() => {
    if (territoriesQuery.data && !dirty) {
      setDrafts(territoriesQuery.data.map(toDraft));
    }
  }, [territoriesQuery.data, dirty]);

  const updateField = <K extends keyof TerritoryDraft>(
    index: number,
    field: K,
    value: TerritoryDraft[K],
  ) => {
    setDirty(true);
    setSaveMessage(null);
    setValidationError(null);
    setDrafts((prev) =>
      prev.map((item, idx) => (idx === index ? { ...item, [field]: value } : item)),
    );
  };

  const handleAdd = () => {
    setDirty(true);
    setSaveMessage(null);
    setValidationError(null);
    setDrafts((prev) => [
      ...prev,
      toDraft({
        slug: `region-${prev.length + 1}`,
        label: "New Territory",
        country: "CA",
        currency: "CAD",
        min_base_salary: 180000,
        priority: (prev.length + 1) * 10,
        patterns_json: [],
        exclude_patterns_json: [],
        ambiguous_city_json: {},
        state_abbrev: "",
        remote_only: false,
      }),
    ]);
  };

  const handleAddRemoteCanada = () => {
    setDirty(true);
    setSaveMessage(null);
    setValidationError(null);
    setDrafts((prev) =>
      prev.some((item) => item.slug.trim() === "remote_canada")
        ? prev
        : [...prev, toDraft(REMOTE_CANADA_DRAFT)],
    );
  };

  const handleAddRemoteUs = () => {
    setDirty(true);
    setSaveMessage(null);
    setValidationError(null);
    setDrafts((prev) =>
      prev.some((item) => item.slug.trim() === "remote_us")
        ? prev
        : [...prev, toDraft(REMOTE_US_DRAFT)],
    );
  };

  const handleRemove = (index: number) => {
    setDirty(true);
    setSaveMessage(null);
    setDrafts((prev) => prev.filter((_, idx) => idx !== index));
  };

  const moveRow = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= drafts.length) return;
    setDirty(true);
    setSaveMessage(null);
    setDrafts((prev) => {
      const next = [...prev];
      const [moved] = next.splice(index, 1);
      next.splice(target, 0, moved);
      return next.map((item, i) => ({ ...item, priority: (i + 1) * 10 }));
    });
  };

  const validate = (rows: TerritoryDraft[]): string | null => {
    const seenSlugs = new Set<string>();
    for (let i = 0; i < rows.length; i += 1) {
      const row = rows[i];
      const slug = row.slug.trim();
      const label = row.label.trim();
      if (!slug) return `Row ${i + 1}: slug is required.`;
      if (!label) return `Row ${i + 1}: label is required.`;
      if (seenSlugs.has(slug)) return `Duplicate territory slug "${slug}".`;
      seenSlugs.add(slug);
      if (
        !Number.isInteger(row.min_base_salary) ||
        row.min_base_salary < 0
      ) {
        return `Row ${i + 1} (${label}): min base salary must be a non-negative integer.`;
      }
    }
    return null;
  };

  const handleSave = async () => {
    const err = validate(drafts);
    if (err) {
      setValidationError(err);
      return;
    }

    setValidationError(null);
    setSaveMessage(null);
    const payload: TerritoryUpsert[] = drafts.map((d) => ({
      slug: d.slug.trim(),
      label: d.label.trim(),
      country: d.country.trim().toUpperCase(),
      currency: d.currency.trim().toUpperCase(),
      min_base_salary: Number(d.min_base_salary),
      priority: Number(d.priority),
      patterns_json: parseLineList(d.patternsText),
      exclude_patterns_json: parseLineList(d.excludePatternsText),
      ambiguous_city_json: d.ambiguous_city_json ?? {},
      state_abbrev: d.state_abbrev?.trim() || null,
      remote_only: Boolean(d.remote_only),
    }));

    try {
      const saved = await replaceMutation.mutateAsync({ territories: payload });
      setDrafts(saved.map(toDraft));
      setDirty(false);
      setSaveMessage(`Saved ${saved.length} territories.`);
    } catch (apiErr) {
      setValidationError(
        apiErr instanceof ApiError ? apiErr.detail : "Failed to save territories.",
      );
    }
  };

  const hasRemoteCanada = drafts.some((item) => item.slug.trim() === "remote_canada");
  const hasRemoteUs = drafts.some((item) => item.slug.trim() === "remote_us");

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-5 lg:p-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-100">
            Territories & Comp Floors
          </h1>
          <p className="mt-0.5 text-sm text-slate-400">
            Configure target regions, priority order, and regional minimum base salaries (CAD/USD).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!hasRemoteCanada && (
            <button
              type="button"
              onClick={handleAddRemoteCanada}
              className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/20"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Remote - Canada
            </button>
          )}
          {!hasRemoteUs && (
            <button
              type="button"
              onClick={handleAddRemoteUs}
              className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/20"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Remote - US
            </button>
          )}
          {dirty && (
            <span className="rounded-full bg-amber-500/15 px-2.5 py-1 text-xs font-medium text-amber-300">
              Unsaved changes
            </span>
          )}
          <button
            type="button"
            onClick={handleAdd}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-100 transition hover:bg-slate-700"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Territory
          </button>
          <button
            type="button"
            disabled={replaceMutation.isPending}
            onClick={() => void handleSave()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" />
            {replaceMutation.isPending ? "Saving..." : "Save Territories"}
          </button>
        </div>
      </div>

      {validationError && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/40 bg-rose-950/50 px-4 py-3 text-sm text-rose-200"
        >
          {validationError}
        </div>
      )}

      {saveMessage && (
        <div
          role="status"
          className="rounded-xl border border-emerald-500/40 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200"
        >
          {saveMessage}
        </div>
      )}

      {territoriesQuery.isLoading ? (
        <div className="text-sm text-slate-400">Loading territories...</div>
      ) : (
        <div className="space-y-4">
          {drafts.map((row, idx) => (
            <section
              key={`${idx}-${row.slug}`}
              aria-label={`Territory ${row.label || idx + 1}`}
              className="rounded-xl border border-slate-800 bg-[#0f172a] p-5"
            >
              <div className="mb-4 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-mono-tabular rounded bg-slate-900 px-2 py-0.5 text-xs text-slate-400 ring-1 ring-slate-800">
                    #{idx + 1} · priority {row.priority}
                  </span>
                  <h2 className="text-sm font-semibold text-slate-100">
                    {row.label || "Untitled Territory"}
                  </h2>
                  {row.remote_only && (
                    <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300 ring-1 ring-emerald-500/30">
                      Remote Only
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    aria-label={`Move ${row.label} up`}
                    onClick={() => moveRow(idx, -1)}
                    disabled={idx === 0}
                    className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100 disabled:opacity-30"
                  >
                    <ArrowUp className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Move ${row.label} down`}
                    onClick={() => moveRow(idx, 1)}
                    disabled={idx === drafts.length - 1}
                    className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100 disabled:opacity-30"
                  >
                    <ArrowDown className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Remove ${row.label}`}
                    onClick={() => handleRemove(idx)}
                    className="rounded p-1.5 text-rose-400 hover:bg-rose-950/60"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <div>
                  <label
                    htmlFor={`terr-label-${idx}`}
                    className="block text-xs font-medium text-slate-400"
                  >
                    Label
                  </label>
                  <input
                    id={`terr-label-${idx}`}
                    value={row.label}
                    onChange={(e) => updateField(idx, "label", e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor={`terr-slug-${idx}`}
                    className="block text-xs font-medium text-slate-400"
                  >
                    Slug
                  </label>
                  <input
                    id={`terr-slug-${idx}`}
                    value={row.slug}
                    onChange={(e) => updateField(idx, "slug", e.target.value)}
                    className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor={`terr-country-${idx}`}
                    className="block text-xs font-medium text-slate-400"
                  >
                    Country / State
                  </label>
                  <div className="mt-1 flex gap-1.5">
                    <input
                      id={`terr-country-${idx}`}
                      aria-label={`Country ${idx + 1}`}
                      value={row.country}
                      onChange={(e) => updateField(idx, "country", e.target.value)}
                      className="w-1/2 rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                    />
                    <input
                      aria-label={`State ${idx + 1}`}
                      placeholder="ON / WA"
                      value={row.state_abbrev ?? ""}
                      onChange={(e) =>
                        updateField(idx, "state_abbrev", e.target.value)
                      }
                      className="w-1/2 rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                    />
                  </div>
                </div>

                <div>
                  <label
                    htmlFor={`terr-currency-${idx}`}
                    className="block text-xs font-medium text-slate-400"
                  >
                    Currency
                  </label>
                  <select
                    id={`terr-currency-${idx}`}
                    value={row.currency}
                    onChange={(e) => updateField(idx, "currency", e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                  >
                    <option value="CAD">CAD</option>
                    <option value="USD">USD</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={`terr-floor-${idx}`}
                    className="block text-xs font-medium text-slate-400"
                  >
                    Min Base Salary
                  </label>
                  <input
                    id={`terr-floor-${idx}`}
                    type="number"
                    value={row.min_base_salary}
                    onChange={(e) =>
                      updateField(
                        idx,
                        "min_base_salary",
                        Number(e.target.value),
                      )
                    }
                    className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                  />
                </div>
              </div>

              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor={`terr-patterns-${idx}`}
                    className="block text-xs font-medium text-slate-400"
                  >
                    Match Patterns (one per line)
                  </label>
                  <textarea
                    id={`terr-patterns-${idx}`}
                    rows={3}
                    value={row.patternsText}
                    onChange={(e) =>
                      updateField(idx, "patternsText", e.target.value)
                    }
                    placeholder={"Toronto\nMarkham\nOttawa"}
                    className="mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-200 focus:border-emerald-500/60 focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor={`terr-exclude-${idx}`}
                    className="block text-xs font-medium text-slate-400"
                  >
                    Exclude Patterns (one per line)
                  </label>
                  <textarea
                    id={`terr-exclude-${idx}`}
                    rows={3}
                    value={row.excludePatternsText}
                    onChange={(e) =>
                      updateField(idx, "excludePatternsText", e.target.value)
                    }
                    placeholder="Toronto, OH"
                    className="mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-200 focus:border-emerald-500/60 focus:outline-none"
                  />
                </div>
              </div>

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-[#090d16] px-3 py-2">
                <label
                  htmlFor={`terr-remote-only-${idx}`}
                  className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-200"
                >
                  <input
                    id={`terr-remote-only-${idx}`}
                    type="checkbox"
                    checked={Boolean(row.remote_only)}
                    onChange={(e) =>
                      updateField(idx, "remote_only", e.target.checked)
                    }
                    className="h-4 w-4 rounded border-slate-700 bg-[#090d16] accent-emerald-500"
                  />
                  Remote Only
                </label>
                <span className="text-[11px] text-slate-500">
                  Requires a remote cue on the matched location token; rejects hybrid and on-site postings.
                </span>
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
