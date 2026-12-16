import { formatSalaryRange } from "../lib/format";

interface SalaryBadgeProps {
  salaryStatus: string;
  salaryMin?: number | null;
  salaryMax?: number | null;
  salaryCurrency?: string | null;
  salaryRaw?: string | null;
}

const STATUS_META: Record<string, { label: string; classes: string }> = {
  meets_floor: {
    label: "Meets Floor",
    classes:
      "bg-emerald-500/10 text-emerald-300 ring-1 ring-inset ring-emerald-500/30",
  },
  straddles_floor: {
    label: "Straddles Floor",
    classes: "bg-amber-500/10 text-amber-300 ring-1 ring-inset ring-amber-500/30",
  },
  unlisted: {
    label: "Salary Unlisted",
    classes: "bg-slate-800/80 text-slate-300 ring-1 ring-inset ring-slate-700",
  },
  below_floor: {
    label: "Below Floor",
    classes: "bg-rose-500/10 text-rose-300 ring-1 ring-inset ring-rose-500/30",
  },
};

export function SalaryBadge({
  salaryStatus,
  salaryMin,
  salaryMax,
  salaryCurrency,
  salaryRaw,
}: SalaryBadgeProps) {
  const meta = STATUS_META[salaryStatus] ?? STATUS_META.unlisted;
  const formatted = formatSalaryRange(
    salaryMin,
    salaryMax,
    salaryCurrency,
    salaryRaw,
  );

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs font-medium ${meta.classes}`}
      title={meta.label}
    >
      <span className="font-mono-tabular">{formatted}</span>
      <span className="opacity-75">· {meta.label}</span>
    </span>
  );
}
