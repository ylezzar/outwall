import {
  AlertCircle,
  CheckCircle2,
  CircleDashed,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import type { CompanyCheckItem, CompanyResponse } from "../../api/types";
import { CompanyFormModal } from "./CompanyFormModal";
import { DeleteCompanyDialog } from "./DeleteCompanyDialog";

interface CompanySourcesSectionProps {
  companies: CompanyResponse[];
  healthMap: Record<string, CompanyCheckItem>;
  isChecking: boolean;
  checkingCompanyId: string | null;
  isUpdatingCompany: boolean;
  onCheckSources: (companyIds?: string[]) => Promise<void>;
  onToggleCompany: (companyId: string, enabled: boolean) => Promise<void>;
  onCompanyDeleted?: (companyId: string) => void;
}

function formatLastChecked(timestamp: string | null | undefined): string {
  if (!timestamp) return "Never checked";
  const parsed = new Date(timestamp);
  if (Number.isNaN(parsed.getTime())) {
    return timestamp;
  }
  return parsed.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function CompanySourcesSection({
  companies,
  healthMap,
  isChecking,
  checkingCompanyId,
  isUpdatingCompany,
  onCheckSources,
  onToggleCompany,
  onCompanyDeleted,
}: CompanySourcesSectionProps) {
  const [formOpen, setFormOpen] = useState(false);
  const [formMode, setFormMode] = useState<"create" | "edit">("create");
  const [editingCompany, setEditingCompany] = useState<CompanyResponse | null>(
    null,
  );
  const [deletingCompany, setDeletingCompany] = useState<CompanyResponse | null>(
    null,
  );

  const openCreateModal = () => {
    setFormMode("create");
    setEditingCompany(null);
    setFormOpen(true);
  };

  const openEditModal = (company: CompanyResponse) => {
    setFormMode("edit");
    setEditingCompany(company);
    setFormOpen(true);
  };

  return (
    <section
      aria-label="Company ATS Sources"
      className="rounded-xl border border-slate-800 bg-[#0f172a] p-5"
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">
            Company ATS Sources
          </h2>
          <p className="text-xs text-slate-400">
            Add, edit, test, verify live health, toggle, or remove tracked public ATS portals.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={openCreateModal}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Company
          </button>
          <button
            type="button"
            disabled={isChecking || companies.length === 0}
            onClick={() => void onCheckSources()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:bg-slate-700 disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${
                isChecking && checkingCompanyId === null ? "animate-spin" : ""
              }`}
            />
            {isChecking && checkingCompanyId === null
              ? "Checking..."
              : "Check Sources"}
          </button>
        </div>
      </div>

      {companies.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-800 bg-[#090d16] px-4 py-6 text-center text-xs text-slate-400">
          No ATS company portals configured yet. Click{" "}
          <strong className="text-slate-200">Add Company</strong> to paste a
          career URL or select a connector.
        </div>
      ) : (
        <div className="divide-y divide-slate-800/80">
          {companies.map((company) => {
            const check = healthMap[company.id];
            const isRowChecking =
              isChecking && checkingCompanyId === company.id;

            let healthBadge: ReactNode;
            let errorDetail: string | null = null;
            if (check) {
              if (check.ok) {
                healthBadge = (
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300 ring-1 ring-emerald-500/30">
                    <CheckCircle2 className="h-3 w-3" />
                    OK ({check.sample_count} samples)
                  </span>
                );
              } else {
                errorDetail = check.error ?? "Health check failed";
                healthBadge = (
                  <span
                    title={errorDetail}
                    aria-label={`Error: ${errorDetail}`}
                    className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2 py-0.5 text-[11px] font-medium text-rose-300 ring-1 ring-rose-500/30"
                  >
                    <AlertCircle className="h-3 w-3" />
                    Error
                  </span>
                );
              }
            } else if (company.last_error) {
              errorDetail = company.last_error;
              healthBadge = (
                <span
                  title={company.last_error}
                  aria-label={`Error: ${company.last_error}`}
                  className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2 py-0.5 text-[11px] font-medium text-rose-300 ring-1 ring-rose-500/30"
                >
                  <AlertCircle className="h-3 w-3" />
                  Error
                </span>
              );
            } else if (company.last_checked_at) {
              healthBadge = (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300 ring-1 ring-emerald-500/30">
                  <CheckCircle2 className="h-3 w-3" />
                  OK
                </span>
              );
            } else {
              healthBadge = (
                <span className="inline-flex items-center gap-1 rounded-full bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-slate-400 ring-1 ring-slate-700">
                  <CircleDashed className="h-3 w-3" />
                  Unchecked
                </span>
              );
            }

            return (
              <div
                key={company.id}
                className="flex flex-wrap items-center justify-between gap-3 py-3"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-slate-100">
                      {company.name}
                    </span>
                    <span className="font-mono-tabular rounded bg-slate-900 px-1.5 py-0.5 text-[11px] text-slate-400 ring-1 ring-slate-800">
                      {company.id}
                    </span>
                    <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[11px] text-slate-300 ring-1 ring-slate-800">
                      {company.connector_type}
                    </span>
                    {company.broad_portal && (
                      <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] font-medium text-amber-300 ring-1 ring-amber-500/30">
                        Broad Portal
                      </span>
                    )}
                    {company.requires_leetcode && (
                      <span className="rounded bg-violet-500/15 px-1.5 py-0.5 text-[11px] font-medium text-violet-300 ring-1 ring-violet-500/30">
                        LeetCode
                      </span>
                    )}
                    {healthBadge}
                  </div>

                  <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-slate-400">
                    <span className="font-mono-tabular">
                      Last checked: {formatLastChecked(company.last_checked_at)}
                    </span>
                    {check?.note && (
                      <span className="text-slate-300">{check.note}</span>
                    )}
                    {errorDetail && (
                      <span className="text-rose-300">{errorDetail}</span>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={isChecking}
                    onClick={() => void onCheckSources([company.id])}
                    className="rounded-md border border-slate-800 bg-[#090d16] px-2.5 py-1 text-xs text-slate-300 transition hover:border-slate-700 hover:text-slate-100 disabled:opacity-50"
                  >
                    {isRowChecking ? "Checking..." : "Check"}
                  </button>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={company.enabled}
                    aria-label={`Toggle ${company.name}`}
                    disabled={isUpdatingCompany}
                    onClick={() =>
                      void onToggleCompany(company.id, !company.enabled)
                    }
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                      company.enabled
                        ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/35"
                        : "bg-slate-800 text-slate-400 ring-1 ring-slate-700"
                    }`}
                  >
                    {company.enabled ? "Enabled" : "Disabled"}
                  </button>
                  <button
                    type="button"
                    aria-label={`Edit ${company.name}`}
                    onClick={() => openEditModal(company)}
                    className="inline-flex items-center gap-1 rounded-md border border-slate-800 bg-[#090d16] px-2.5 py-1 text-xs text-slate-300 transition hover:border-slate-700 hover:text-slate-100"
                  >
                    <Pencil className="h-3 w-3" />
                    Edit
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${company.name}`}
                    onClick={() => setDeletingCompany(company)}
                    className="inline-flex items-center gap-1 rounded-md border border-rose-500/30 bg-rose-950/30 px-2.5 py-1 text-xs text-rose-300 transition hover:border-rose-500/50 hover:bg-rose-950/50"
                  >
                    <Trash2 className="h-3 w-3" />
                    Delete
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <CompanyFormModal
        open={formOpen}
        mode={formMode}
        initialCompany={editingCompany}
        onClose={() => setFormOpen(false)}
      />

      <DeleteCompanyDialog
        company={deletingCompany}
        onClose={() => setDeletingCompany(null)}
        onDeleted={onCompanyDeleted}
      />
    </section>
  );
}
