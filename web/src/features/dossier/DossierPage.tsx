import { Download, FileUp, Plus, Save, ShieldAlert, Trash2 } from "lucide-react";
import { useEffect, useState, type ChangeEvent, type DragEvent } from "react";
import { ApiError } from "../../api/client";
import {
  useAppendDossier,
  useDossier,
  useExportDossierYaml,
  useImportDossierYaml,
  useUpsertDossier,
} from "../../api/queries";
import type {
  DossierResponse,
  DossierUpsertRequest,
  NonExperienceGuardrail,
  WorkAuthorization,
} from "../../api/types";

const EMPTY_AUTH: WorkAuthorization = {
  us_citizen: false,
  canadian_citizen: false,
  us_work_authorized: false,
  canada_work_authorized: false,
  requires_sponsorship: false,
  has_security_clearance: false,
  security_clearances: [],
  itar_eligible: false,
  notes: null,
};

function dossierToDraft(d?: DossierResponse | null): DossierUpsertRequest {
  return {
    headline: d?.headline ?? "",
    summary: d?.summary ?? "",
    work_authorization: { ...EMPTY_AUTH, ...(d?.work_authorization ?? {}) },
    role_archetypes: d?.role_archetypes ?? [],
    skills: d?.skills ?? [],
    verified_skills: d?.verified_skills ?? [],
    experience_highlights: d?.experience_highlights ?? [],
    verified_facts: d?.verified_facts ?? [],
    education: d?.education ?? [],
    publications: d?.publications ?? [],
    publication_records: d?.publication_records ?? [],
    optional_academic_experience: d?.optional_academic_experience ?? {
      include_by_default: false,
      roles: [],
    },
    non_experience_guardrails: d?.non_experience_guardrails ?? [],
    years_of_experience: d?.years_of_experience ?? null,
    yoe_green_max_overage: d?.yoe_green_max_overage ?? 2,
    yoe_amber_max_overage: d?.yoe_amber_max_overage ?? 4,
  };
}

function validateExperienceGuardrails(
  overrideText: string,
  greenText: string,
  amberText: string,
): {
  error: string | null;
  yearsOfExperience: number | null;
  greenOverage: number | null;
  amberOverage: number | null;
} {
  const trimmedOverride = overrideText.trim();
  let yearsOfExperience: number | null = null;
  if (trimmedOverride !== "") {
    const parsedYoe = Number(trimmedOverride);
    if (!Number.isFinite(parsedYoe) || parsedYoe < 0 || parsedYoe > 60) {
      return {
        error: "Years of experience override must be a number between 0 and 60.",
        yearsOfExperience: null,
        greenOverage: null,
        amberOverage: null,
      };
    }
    yearsOfExperience = parsedYoe;
  }

  const trimmedGreen = greenText.trim();
  const parsedGreen = Number(trimmedGreen);
  if (
    trimmedGreen === "" ||
    !Number.isInteger(parsedGreen) ||
    parsedGreen < 0 ||
    parsedGreen > 20
  ) {
    return {
      error: "Max Green stretch must be an integer between 0 and 20.",
      yearsOfExperience,
      greenOverage: null,
      amberOverage: null,
    };
  }

  const trimmedAmber = amberText.trim();
  const parsedAmber = Number(trimmedAmber);
  if (
    trimmedAmber === "" ||
    !Number.isInteger(parsedAmber) ||
    parsedAmber < 0 ||
    parsedAmber > 30
  ) {
    return {
      error: "Max Amber stretch must be an integer between 0 and 30.",
      yearsOfExperience,
      greenOverage: parsedGreen,
      amberOverage: null,
    };
  }

  if (parsedAmber < parsedGreen) {
    return {
      error: "Max Amber stretch must be greater than or equal to Max Green stretch.",
      yearsOfExperience,
      greenOverage: parsedGreen,
      amberOverage: parsedAmber,
    };
  }

  return {
    error: null,
    yearsOfExperience,
    greenOverage: parsedGreen,
    amberOverage: parsedAmber,
  };
}

export function DossierPage() {
  const dossierQuery = useDossier();
  const upsertMutation = useUpsertDossier();
  const appendMutation = useAppendDossier();
  const importYamlMutation = useImportDossierYaml();
  const exportYamlMutation = useExportDossierYaml();

  const [draft, setDraft] = useState<DossierUpsertRequest>(() =>
    dossierToDraft(null),
  );
  const [editingNew, setEditingNew] = useState(false);
  const [yamlText, setYamlText] = useState("");
  const [quickGuardrailSkill, setQuickGuardrailSkill] = useState("");
  const [quickGuardrailReason, setQuickGuardrailReason] = useState("");
  const [newArchetypeName, setNewArchetypeName] = useState("");
  const [newCategoryName, setNewCategoryName] = useState("");
  const [newCategoryItems, setNewCategoryItems] = useState("");
  const [yoeOverrideText, setYoeOverrideText] = useState("");
  const [yoeGreenText, setYoeGreenText] = useState("2");
  const [yoeAmberText, setYoeAmberText] = useState("4");
  const [yoeError, setYoeError] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const dossier = dossierQuery.data;

  const syncYoeInputs = (d?: DossierResponse | null) => {
    setYoeOverrideText(
      d?.years_of_experience != null ? String(d.years_of_experience) : "",
    );
    setYoeGreenText(String(d?.yoe_green_max_overage ?? 2));
    setYoeAmberText(String(d?.yoe_amber_max_overage ?? 4));
    setYoeError(null);
  };

  useEffect(() => {
    if (dossier) {
      setDraft(dossierToDraft(dossier));
      syncYoeInputs(dossier);
      setEditingNew(false);
    }
  }, [dossier]);

  const yoeValidation = validateExperienceGuardrails(
    yoeOverrideText,
    yoeGreenText,
    yoeAmberText,
  );
  const previewEffectiveYoe = (() => {
    const trimmed = yoeOverrideText.trim();
    if (trimmed !== "") {
      const parsed = Number(trimmed);
      if (Number.isFinite(parsed) && parsed >= 0 && parsed <= 60) {
        return Math.floor(parsed + 0.5);
      }
      return null;
    }
    return dossier?.effective_years_of_experience ?? null;
  })();

  const handleSaveDossier = async () => {
    setErrorMessage(null);
    setSuccessMessage(null);
    if (yoeValidation.error) {
      setYoeError(yoeValidation.error);
      return;
    }
    setYoeError(null);
    try {
      const payload: DossierUpsertRequest = {
        ...draft,
        years_of_experience: yoeValidation.yearsOfExperience,
        yoe_green_max_overage: yoeValidation.greenOverage ?? 2,
        yoe_amber_max_overage: yoeValidation.amberOverage ?? 4,
      };
      const saved = await upsertMutation.mutateAsync(payload);
      setDraft(dossierToDraft(saved));
      syncYoeInputs(saved);
      setSuccessMessage("Dossier saved.");
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.detail : "Failed to save dossier.",
      );
    }
  };

  const handleImportYaml = async () => {
    if (!yamlText.trim()) {
      setErrorMessage("Paste YAML content or select a .yaml/.yml file first.");
      return;
    }
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      const imported = await importYamlMutation.mutateAsync({
        yaml_content: yamlText,
      });
      setDraft(dossierToDraft(imported));
      syncYoeInputs(imported);
      setSuccessMessage("YAML imported and PII stripped cleanly.");
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.detail : "YAML import failed.",
      );
    }
  };

  const handleExportYaml = async () => {
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      const exported = await exportYamlMutation.mutateAsync();
      const blob = new Blob([exported.yaml_content], {
        type: "application/x-yaml",
      });
      const downloadUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = downloadUrl;
      anchor.download = exported.filename || "master_experience.yaml";
      document.body.appendChild(anchor);
      try {
        anchor.click();
      } finally {
        anchor.remove();
        URL.revokeObjectURL(downloadUrl);
      }
      setSuccessMessage(`Downloaded ${anchor.download}.`);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.detail : "YAML export failed.",
      );
    }
  };

  const handleFileChange = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setYamlText(text);
    setErrorMessage(null);
  };

  const handleDrop = async (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    const file = event.dataTransfer.files?.[0];
    if (!file) return;
    const text = await file.text();
    setYamlText(text);
    setErrorMessage(null);
  };

  const handleQuickAddGuardrail = async () => {
    const skill = quickGuardrailSkill.trim();
    if (!skill) return;
    setErrorMessage(null);
    setSuccessMessage(null);
    const guardrail: NonExperienceGuardrail = {
      skill,
      keywords: [skill],
      reason: quickGuardrailReason.trim() || null,
      require_mandatory_context: true,
      do_not_claim: true,
      do_not_ask_again: true,
    };

    if (!dossier) {
      setDraft((prev) => ({
        ...prev,
        non_experience_guardrails: [
          ...(prev.non_experience_guardrails ?? []),
          guardrail,
        ],
      }));
      setQuickGuardrailSkill("");
      setQuickGuardrailReason("");
      return;
    }

    try {
      const updated = await appendMutation.mutateAsync({
        non_experience_guardrails: [guardrail],
      });
      setDraft(dossierToDraft(updated));
      setQuickGuardrailSkill("");
      setQuickGuardrailReason("");
      setSuccessMessage(`Added guardrail "${skill}".`);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.detail : "Failed to append guardrail.",
      );
    }
  };

  const handleAddSkillCategory = () => {
    const category = newCategoryName.trim();
    const items = newCategoryItems
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (!category || items.length === 0) return;

    setDraft((prev) => ({
      ...prev,
      skills: [...(prev.skills ?? []), { category, items }],
    }));
    setNewCategoryName("");
    setNewCategoryItems("");
  };

  const handleAddArchetype = () => {
    const name = newArchetypeName.trim();
    if (!name) return;
    setDraft((prev) => ({
      ...prev,
      role_archetypes: [
        ...(prev.role_archetypes ?? []),
        { name, target_titles: [], key_strengths: [], priority: 100 },
      ],
    }));
    setNewArchetypeName("");
  };

  const auth = draft.work_authorization ?? EMPTY_AUTH;
  const showEmptyOnboarding = !dossierQuery.isLoading && dossier === null && !editingNew;

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-5 lg:p-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-100">
            Candidate Dossier
          </h1>
          <p className="mt-0.5 text-sm text-slate-400">
            Verified skills, work authorization, role archetypes, and hard non-experience guardrails.
          </p>
        </div>

        {!showEmptyOnboarding && (
          <button
            type="button"
            disabled={upsertMutation.isPending}
            onClick={() => void handleSaveDossier()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" />
            {upsertMutation.isPending ? "Saving..." : "Save Dossier"}
          </button>
        )}
      </div>

      {errorMessage && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/40 bg-rose-950/50 px-4 py-3 text-sm text-rose-200"
        >
          {errorMessage}
        </div>
      )}

      {successMessage && (
        <div
          role="status"
          className="rounded-xl border border-emerald-500/40 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200"
        >
          {successMessage}
        </div>
      )}

      {/* Runtime YAML Import Card (Always accessible including onboarding) */}
      <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              Import Runtime YAML
            </h2>
            <p className="text-xs text-slate-400">
              Load a local experience YAML file in browser memory. Contact PII is stripped automatically by the API.
            </p>
          </div>
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-700">
            <FileUp className="h-3.5 w-3.5" />
            Choose YAML File
            <input
              type="file"
              accept=".yaml,.yml,text/yaml"
              onChange={(e) => void handleFileChange(e)}
              className="sr-only"
            />
          </label>
        </div>

        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => void handleDrop(e)}
        >
          <textarea
            aria-label="YAML content"
            rows={5}
            value={yamlText}
            onChange={(e) => setYamlText(e.target.value)}
            placeholder="Paste master_experience.yaml content or drag & drop a .yaml file here..."
            className="font-mono-tabular w-full rounded-lg border border-slate-800 bg-[#090d16] p-3 text-xs text-slate-200 placeholder:text-slate-500 focus:border-emerald-500/60 focus:outline-none"
          />
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
          {dossier && (
            <button
              type="button"
              disabled={exportYamlMutation.isPending}
              onClick={() => void handleExportYaml()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3.5 py-1.5 text-xs font-semibold text-slate-100 transition hover:bg-slate-700 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" />
              {exportYamlMutation.isPending ? "Exporting..." : "Export Master YAML"}
            </button>
          )}
          <button
            type="button"
            disabled={importYamlMutation.isPending}
            onClick={() => void handleImportYaml()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-1.5 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-500/25 disabled:opacity-50"
          >
            {importYamlMutation.isPending ? "Importing..." : "Import YAML"}
          </button>
        </div>
      </section>

      {dossierQuery.isLoading ? (
        <div className="text-sm text-slate-400">Loading dossier...</div>
      ) : showEmptyOnboarding ? (
        <section className="rounded-xl border border-slate-800 bg-[#0f172a] p-8 text-center">
          <h2 className="text-base font-semibold text-slate-100">
            No Dossier Configured Yet
          </h2>
          <p className="mx-auto mt-1 max-w-md text-sm text-slate-400">
            Import your experience YAML above or initialize a structured Dossier form to unlock Flare AI scoring and dealbreaker guardrails.
          </p>
          <button
            type="button"
            onClick={() => setEditingNew(true)}
            className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-slate-100 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-white"
          >
            <Plus className="h-3.5 w-3.5" />
            Initialize Structured Dossier
          </button>
        </section>
      ) : (
        <div className="space-y-6">
          {/* Headline & Summary */}
          <section className="space-y-4 rounded-xl border border-slate-800 bg-[#0f172a] p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-100">
                Profile Summary
              </h2>
              {dossier?.updated_at && (
                <span className="font-mono-tabular text-xs text-slate-400">
                  Updated: {dossier.updated_at}
                </span>
              )}
            </div>

            <div>
              <label
                htmlFor="dossier-headline"
                className="block text-xs font-medium text-slate-400"
              >
                Headline
              </label>
              <input
                id="dossier-headline"
                value={draft.headline ?? ""}
                onChange={(e) =>
                  setDraft((prev) => ({ ...prev, headline: e.target.value }))
                }
                className="mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="dossier-summary"
                className="block text-xs font-medium text-slate-400"
              >
                Summary
              </label>
              <textarea
                id="dossier-summary"
                rows={3}
                value={draft.summary ?? ""}
                onChange={(e) =>
                  setDraft((prev) => ({ ...prev, summary: e.target.value }))
                }
                className="mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
              />
            </div>
          </section>

          {/* Experience & Seniority Guardrails */}
          <section className="space-y-4 rounded-xl border border-slate-800 bg-[#0f172a] p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold text-slate-100">
                  Experience &amp; Seniority Guardrails
                </h2>
                <p className="text-xs text-slate-400">
                  Set an optional decimal override (rounded half-up) and Green/Amber stretch tolerances for newly scored roles.
                </p>
              </div>
              {previewEffectiveYoe != null && (
                <span className="font-mono-tabular rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-xs text-slate-200">
                  Effective: {previewEffectiveYoe} yrs
                </span>
              )}
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <label
                  htmlFor="dossier-yoe-override"
                  className="block text-xs font-medium text-slate-400"
                >
                  Years of Experience Override
                </label>
                <input
                  id="dossier-yoe-override"
                  type="number"
                  step="0.25"
                  min="0"
                  max="60"
                  value={yoeOverrideText}
                  onChange={(e) => {
                    setYoeOverrideText(e.target.value);
                    setYoeError(null);
                  }}
                  placeholder={
                    dossier?.effective_years_of_experience != null
                      ? `Auto (${dossier.effective_years_of_experience} yrs)`
                      : "Auto from highlights"
                  }
                  className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-emerald-500/60 focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="dossier-yoe-green-overage"
                  className="block text-xs font-medium text-slate-400"
                >
                  Max Green Stretch (+yrs)
                </label>
                <input
                  id="dossier-yoe-green-overage"
                  type="number"
                  step="1"
                  min="0"
                  max="20"
                  value={yoeGreenText}
                  onChange={(e) => {
                    setYoeGreenText(e.target.value);
                    setYoeError(null);
                  }}
                  className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="dossier-yoe-amber-overage"
                  className="block text-xs font-medium text-slate-400"
                >
                  Max Amber Stretch (+yrs)
                </label>
                <input
                  id="dossier-yoe-amber-overage"
                  type="number"
                  step="1"
                  min="0"
                  max="30"
                  value={yoeAmberText}
                  onChange={(e) => {
                    setYoeAmberText(e.target.value);
                    setYoeError(null);
                  }}
                  className="font-mono-tabular mt-1 w-full rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2 text-sm text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                />
              </div>
            </div>

            {yoeError && (
              <div
                role="alert"
                className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-200"
              >
                {yoeError}
              </div>
            )}

            {previewEffectiveYoe != null &&
            yoeValidation.error === null &&
            yoeValidation.greenOverage !== null &&
            yoeValidation.amberOverage !== null ? (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <span className="font-mono-tabular rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1 text-xs font-medium text-emerald-200">
                  Green: 0–{previewEffectiveYoe + yoeValidation.greenOverage} yrs
                </span>
                <span className="font-mono-tabular rounded-full border border-amber-500/40 bg-amber-500/15 px-3 py-1 text-xs font-medium text-amber-200">
                  {yoeValidation.amberOverage > yoeValidation.greenOverage
                    ? `Amber: ${previewEffectiveYoe + yoeValidation.greenOverage + 1}–${previewEffectiveYoe + yoeValidation.amberOverage} yrs`
                    : "Amber: Disabled"}
                </span>
                <span className="font-mono-tabular rounded-full border border-rose-500/40 bg-rose-500/15 px-3 py-1 text-xs font-medium text-rose-200">
                  Red: {previewEffectiveYoe + yoeValidation.amberOverage + 1}+ yrs
                </span>
              </div>
            ) : previewEffectiveYoe == null && !yoeValidation.error ? (
              <p className="text-xs text-slate-500">
                YoE guardrails activate once an override or parseable experience highlight dates are saved.
              </p>
            ) : null}
          </section>

          {/* Work Authorization */}
          <section className="space-y-3 rounded-xl border border-slate-800 bg-[#0f172a] p-5">
            <h2 className="text-sm font-semibold text-slate-100">
              Work Authorization & Clearances
            </h2>
            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
              {(
                [
                  ["canadian_citizen", "Canadian Citizen"],
                  ["canada_work_authorized", "Canada Work Authorized"],
                  ["us_citizen", "U.S. Citizen"],
                  ["us_work_authorized", "U.S. Work Authorized"],
                  ["requires_sponsorship", "Requires Sponsorship"],
                  ["has_security_clearance", "Has Security Clearance"],
                  ["itar_eligible", "ITAR Eligible"],
                ] as const
              ).map(([key, label]) => (
                <label
                  key={key}
                  className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-800 bg-[#090d16] px-3 py-2 text-xs text-slate-200"
                >
                  <input
                    type="checkbox"
                    checked={Boolean(auth[key])}
                    onChange={(e) =>
                      setDraft((prev) => ({
                        ...prev,
                        work_authorization: {
                          ...EMPTY_AUTH,
                          ...prev.work_authorization,
                          [key]: e.target.checked,
                        },
                      }))
                    }
                    className="rounded border-slate-700 bg-slate-900 accent-emerald-500"
                  />
                  {label}
                </label>
              ))}
            </div>
          </section>

          {/* Role Archetypes & Skills */}
          <div className="grid gap-5 lg:grid-cols-2">
            <section className="space-y-3 rounded-xl border border-slate-800 bg-[#0f172a] p-5">
              <h2 className="text-sm font-semibold text-slate-100">
                Role Archetypes
              </h2>
              <ul className="space-y-2">
                {(draft.role_archetypes ?? []).map((arch, idx) => (
                  <li
                    key={`${arch.name}-${idx}`}
                    className="flex items-start justify-between gap-2 rounded-lg border border-slate-800 bg-[#090d16] p-3 text-xs"
                  >
                    <div>
                      <div className="font-semibold text-slate-100">
                        {arch.name}
                      </div>
                      {arch.description && (
                        <div className="mt-0.5 text-slate-400">
                          {arch.description}
                        </div>
                      )}
                    </div>
                    <button
                      type="button"
                      aria-label={`Remove archetype ${arch.name}`}
                      onClick={() =>
                        setDraft((prev) => ({
                          ...prev,
                          role_archetypes: (prev.role_archetypes ?? []).filter(
                            (_, i) => i !== idx,
                          ),
                        }))
                      }
                      className="text-rose-400 hover:text-rose-300"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
              <div className="flex gap-2">
                <input
                  aria-label="New role archetype"
                  value={newArchetypeName}
                  onChange={(e) => setNewArchetypeName(e.target.value)}
                  placeholder="Add role archetype..."
                  className="flex-1 rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-100"
                />
                <button
                  type="button"
                  onClick={handleAddArchetype}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
                >
                  Add
                </button>
              </div>
            </section>

            <section className="space-y-3 rounded-xl border border-slate-800 bg-[#0f172a] p-5">
              <h2 className="text-sm font-semibold text-slate-100">
                Verified Skills
              </h2>
              <div className="space-y-2">
                {(draft.skills ?? []).map((cat, idx) => (
                  <div
                    key={`${cat.category}-${idx}`}
                    className="rounded-lg border border-slate-800 bg-[#090d16] p-3 text-xs"
                  >
                    <div className="font-semibold text-emerald-400">
                      {cat.category}
                    </div>
                    <div className="mt-1 text-slate-300">
                      {(cat.items ?? []).join(", ")}
                    </div>
                  </div>
                ))}
              </div>
              {dossier?.verified_skills && dossier.verified_skills.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {dossier.verified_skills.map((skill) => (
                    <span
                      key={skill}
                      className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300"
                    >
                      {skill}
                    </span>
                  ))}
                </div>
              )}
              <div className="grid grid-cols-5 gap-2">
                <input
                  aria-label="Skill category"
                  value={newCategoryName}
                  onChange={(e) => setNewCategoryName(e.target.value)}
                  placeholder="Category"
                  className="col-span-2 rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-100"
                />
                <input
                  aria-label="Skill items"
                  value={newCategoryItems}
                  onChange={(e) => setNewCategoryItems(e.target.value)}
                  placeholder="Comma-separated skills"
                  className="col-span-2 rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-100"
                />
                <button
                  type="button"
                  onClick={handleAddSkillCategory}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-2 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
                >
                  Add
                </button>
              </div>
            </section>
          </div>

          {/* Experience, Education & Publications Summary */}
          {((draft.experience_highlights?.length ?? 0) > 0 ||
            (draft.education?.length ?? 0) > 0 ||
            (draft.publications?.length ?? 0) > 0) && (
            <section className="space-y-4 rounded-xl border border-slate-800 bg-[#0f172a] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-100">
                  Imported Experience, Education & Publications
                </h2>
                <span className="text-xs text-slate-400">
                  Managed via YAML import; preserved on save
                </span>
              </div>

              {(draft.experience_highlights?.length ?? 0) > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-medium uppercase tracking-wide text-slate-400">
                    Experience ({draft.experience_highlights?.length ?? 0})
                  </h3>
                  <div className="space-y-2">
                    {(draft.experience_highlights ?? []).map((exp, idx) => (
                      <div
                        key={`${exp.role}-${idx}`}
                        className="rounded-lg border border-slate-800 bg-[#090d16] p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-slate-100">
                            {exp.role}
                          </span>
                          {exp.period && (
                            <span className="font-mono-tabular text-slate-400">
                              {exp.period}
                            </span>
                          )}
                        </div>
                        {(exp.organization || exp.location) && (
                          <div className="mt-0.5 text-slate-400">
                            {[exp.organization, exp.location]
                              .filter(Boolean)
                              .join(" · ")}
                          </div>
                        )}
                        <div className="mt-1 text-[11px] text-slate-500">
                          {(exp.highlights ?? []).length} verified bullets
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {(draft.education?.length ?? 0) > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-medium uppercase tracking-wide text-slate-400">
                    Education ({draft.education?.length ?? 0})
                  </h3>
                  <div className="space-y-2">
                    {(draft.education ?? []).map((edu, idx) => (
                      <div
                        key={`${edu.degree}-${idx}`}
                        className="rounded-lg border border-slate-800 bg-[#090d16] p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-slate-100">
                            {edu.degree}
                          </span>
                          {edu.period && (
                            <span className="font-mono-tabular text-slate-400">
                              {edu.period}
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 text-slate-400">
                          {[edu.institution, edu.location]
                            .filter(Boolean)
                            .join(" · ")}
                        </div>
                        {edu.note && (
                          <div className="mt-1 text-[11px] text-slate-300">
                            {edu.note}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {(draft.publications?.length ?? 0) > 0 && (
                <div className="space-y-1.5">
                  <h3 className="text-xs font-medium uppercase tracking-wide text-slate-400">
                    Publications ({draft.publications?.length ?? 0})
                  </h3>
                  <ul className="space-y-1.5">
                    {(draft.publications ?? []).map((pub, idx) => (
                      <li
                        key={`${pub}-${idx}`}
                        className="rounded-lg border border-slate-800 bg-[#090d16] p-2.5 text-xs text-slate-300"
                      >
                        {pub}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          )}

          {/* Non-Experience Guardrails */}
          <section className="space-y-4 rounded-xl border border-slate-800 bg-[#0f172a] p-5">
            <div className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-rose-400" />
              <h2 className="text-sm font-semibold text-slate-100">
                Non-Experience Guardrails
              </h2>
            </div>

            <div className="space-y-2">
              {(draft.non_experience_guardrails ?? []).map((g, idx) => (
                <div
                  key={`${g.skill}-${idx}`}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-[#090d16] p-3 text-xs"
                >
                  <div>
                    <span className="font-semibold text-rose-300">{g.skill}</span>
                    {g.reason && (
                      <span className="ml-2 text-slate-400">— {g.reason}</span>
                    )}
                    <div className="mt-1 flex flex-wrap gap-2 text-[11px] text-slate-400">
                      <span>
                        Mandatory Context:{" "}
                        {g.require_mandatory_context ? "Yes" : "No"}
                      </span>
                      <span>Do Not Claim: {g.do_not_claim ? "Yes" : "No"}</span>
                      <span>
                        Do Not Ask Again: {g.do_not_ask_again ? "Yes" : "No"}
                      </span>
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-label={`Remove guardrail ${g.skill}`}
                    onClick={() =>
                      setDraft((prev) => ({
                        ...prev,
                        non_experience_guardrails: (
                          prev.non_experience_guardrails ?? []
                        ).filter((_, i) => i !== idx),
                      }))
                    }
                    className="text-rose-400 hover:text-rose-300"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>

            <div className="grid gap-2 border-t border-slate-800 pt-3 sm:grid-cols-5">
              <input
                aria-label="Guardrail skill"
                value={quickGuardrailSkill}
                onChange={(e) => setQuickGuardrailSkill(e.target.value)}
                placeholder="Skill (e.g., CUDA)"
                className="sm:col-span-2 rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-100"
              />
              <input
                aria-label="Guardrail reason"
                value={quickGuardrailReason}
                onChange={(e) => setQuickGuardrailReason(e.target.value)}
                placeholder="Reason (optional)"
                className="sm:col-span-2 rounded-lg border border-slate-800 bg-[#090d16] px-2.5 py-1.5 text-xs text-slate-100"
              />
              <button
                type="button"
                disabled={appendMutation.isPending}
                onClick={() => void handleQuickAddGuardrail()}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-700"
              >
                <Plus className="h-3.5 w-3.5" />
                Quick Add Guardrail
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
