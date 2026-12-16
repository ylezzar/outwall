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
