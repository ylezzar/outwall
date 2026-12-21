const postedDateFormatter = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

export function formatPostedDate(postedAt?: string | null): string {
  if (!postedAt) return "Date not listed";
  let normalized = postedAt;
  if (/^\d{4}-\d{2}-\d{2}$/.test(postedAt)) {
    normalized = `${postedAt}T00:00:00Z`;
  } else if (!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(postedAt)) {
    normalized = `${postedAt}Z`;
  }
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return "Date not listed";
  return postedDateFormatter.format(date);
}

export function formatSalaryRange(
  salaryMin?: number | null,
  salaryMax?: number | null,
  currency?: string | null,
  raw?: string | null,
): string {
  const cur = currency ?? "";
  const fmt = (n: number) => `$${Math.round(n / 1000)}k`;
  if (typeof salaryMin === "number" && typeof salaryMax === "number") {
    return `${fmt(salaryMin)}–${fmt(salaryMax)}${cur ? ` ${cur}` : ""}`;
  }
  if (typeof salaryMin === "number") {
    return `${fmt(salaryMin)}+${cur ? ` ${cur}` : ""}`;
  }
  if (typeof salaryMax === "number") {
    return `Up to ${fmt(salaryMax)}${cur ? ` ${cur}` : ""}`;
  }
  if (raw && raw.trim()) {
    return raw.trim();
  }
  return "Unlisted";
}
