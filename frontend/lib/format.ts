/** Number / unit / date formatting. Values are shown exactly as returned; only presentation is applied. */

const nf = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
const compact = new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 });

export function formatNumber(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return nf.format(v);
}

export function formatCompact(v: number): string {
  return Math.abs(v) >= 100_000 ? compact.format(v) : nf.format(v);
}

const CURRENCY = new Set(["inr", "rs", "rupees", "₹"]);

/** "Avg rating: change first to last point (%)" -> "Avg rating: change from first to last" (plain wording for non-technical readers). */
export function friendlyMetricName(name: string): string {
  const [base, stat] = name.split(/:\s*/, 2) as [string, string | undefined];
  const map: Record<string, string> = { mean: "average", "change first to last point (%)": "change from first to last", median: "typical (median)", min: "lowest", max: "highest", sum: "total", count: "count" };
  const label = humanize(base.replace(/\bavg\b/i, "average"));
  return stat ? `${label}: ${map[stat.trim().toLowerCase()] ?? stat}` : label;
}

export function formatValue(v: number | null | undefined, unit?: string | null): string {
  if (v === null || v === undefined) return "—";
  const u = (unit ?? "").trim();
  const l = u.toLowerCase();
  if (l === "1-5") return `${formatNumber(v)} out of 5`;
  if (l === "%" || l === "percent" || l === "pct") return `${formatNumber(v)}%`;
  if (CURRENCY.has(l)) return `₹${formatNumber(v)}`;
  return u ? `${formatNumber(v)} ${u}` : formatNumber(v);
}

export function formatCell(v: string | number | boolean | null): string {
  if (v === null) return "—";
  if (typeof v === "number") return formatNumber(v);
  return String(v);
}

/** "avg_delivery_minutes" -> "Avg delivery minutes" */
export function humanize(name: string): string {
  const s = name.replace(/[_-]+/g, " ").trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : name;
}

export type DateGroup = "Today" | "Yesterday" | "Previous 7 days" | "Previous 30 days" | "Older";
export const GROUP_ORDER: DateGroup[] = ["Today", "Yesterday", "Previous 7 days", "Previous 30 days", "Older"];

export function dateGroup(iso: string, now: Date = new Date()): DateGroup {
  const d = new Date(iso);
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((start(now) - start(d)) / 86_400_000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days <= 7) return "Previous 7 days";
  if (days <= 30) return "Previous 30 days";
  return "Older";
}

export function tableToCsv(columns: string[], rows: (string | number | boolean | null)[][]): string {
  const esc = (v: string | number | boolean | null) => {
    let s = v === null ? "" : String(v);
    if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`; // neutralise spreadsheet formula injection
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [columns, ...rows].map((r) => r.map(esc).join(",")).join("\r\n");
}
