interface FlareBadgeProps {
  flare: string | null | undefined;
  score?: number | null;
  compact?: boolean;
}

const FLARE_STYLES: Record<
  string,
  { label: string; dot: string; badge: string }
> = {
  green: {
    label: "Green Flare",
    dot: "bg-emerald-400",
    badge:
      "bg-emerald-500/12 text-emerald-300 ring-1 ring-inset ring-emerald-500/35",
  },
  amber: {
    label: "Amber Flare",
    dot: "bg-amber-400",
    badge: "bg-amber-500/12 text-amber-300 ring-1 ring-inset ring-amber-500/35",
  },
  red: {
    label: "Red Flare",
    dot: "bg-rose-400",
    badge: "bg-rose-500/12 text-rose-300 ring-1 ring-inset ring-rose-500/35",
  },
};

export function FlareBadge({ flare, score, compact = false }: FlareBadgeProps) {
  const key = flare?.toLowerCase() ?? "";
  const style = FLARE_STYLES[key] ?? {
    label: "Pending",
    dot: "bg-slate-400",
    badge: "bg-slate-800/80 text-slate-300 ring-1 ring-inset ring-slate-700",
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium tracking-tight ${style.badge}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${style.dot}`} />
      <span>{compact ? style.label.replace(" Flare", "") : style.label}</span>
      {typeof score === "number" && (
        <span className="font-mono-tabular border-l border-current/25 pl-1.5 text-[11px] font-semibold">
          {score}
        </span>
      )}
    </span>
  );
}
