/** Pure conversion of a validated ChartSpec into a Plotly figure. Only the returned values are plotted; nothing is invented. */
import type { ChartSpec } from "@/types/api";
import { humanize } from "@/lib/format";

export const PALETTE = ["#14B8A6", "#38BDF8", "#34D399", "#FBBF24", "#A78BFA", "#FA746F"];

export interface Figure {
  data: Record<string, unknown>[];
  layout: Record<string, unknown>;
}

const num = (v: number | null): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

export function isPlottable(spec: ChartSpec): boolean {
  if (spec.kind === "kpi" || spec.kind === "map") return false;
  if (spec.series.length === 0) return false;
  if (spec.kind === "scatter") return spec.series.length >= 2 && spec.series[0]!.values.some((v) => v !== null);
  return spec.series.some((s) => s.values.some((v) => v !== null));
}

export function buildFigure(spec: ChartSpec): Figure | null {
  if (!isPlottable(spec)) return null;
  const xTitle = spec.x?.label ? humanize(spec.x.label) : undefined;
  const yTitle = [spec.y?.label ? humanize(spec.y.label) : "", spec.y?.unit ?? spec.unit ?? ""].filter(Boolean).join(" · ") || undefined;
  let data: Record<string, unknown>[] = [];
  const layout: Record<string, unknown> = { xaxis: { title: { text: xTitle } }, yaxis: { title: { text: yTitle } }, barmode: "group" };

  if (spec.kind === "line" && spec.labels.length < 2) {
    // one x position with several series (e.g. categories in one month) cannot be a trend line: compare as bars
    const pts = spec.series.map((x) => ({ n: humanize(x.name), v: num(x.values[0] ?? null) })).filter((q) => q.v !== null);
    if (!pts.length) return null;
    return {
      data: [{ type: "bar", x: pts.map((q) => q.n), y: pts.map((q) => q.v), marker: { color: PALETTE[0] }, name: yTitle ?? "Value" }],
      layout: { xaxis: { title: { text: undefined } }, yaxis: { title: { text: yTitle } }, showlegend: false },
    };
  }
  switch (spec.kind) {
    case "line":
      data = spec.series.map((s, i) => ({
        type: "scatter",
        mode: "lines+markers",
        name: humanize(s.name),
        x: spec.labels,
        y: s.values.map(num),
        line: { color: PALETTE[i % PALETTE.length], width: 2.25 },
        marker: { size: 6 },
        connectgaps: false,
      }));
      break;
    case "bar":
      data = spec.series.map((s, i) => ({ type: "bar", name: humanize(s.name), x: spec.labels, y: s.values.map(num), marker: { color: PALETTE[i % PALETTE.length] } }));
      break;
    case "histogram": {
      // labels are the bin edges (n+1), the single series holds n counts
      const counts = spec.series[0]!.values.map(num);
      const bins = counts.map((_, i) => `${spec.labels[i] ?? ""}–${spec.labels[i + 1] ?? ""}`);
      data = [{ type: "bar", name: "Count", x: bins, y: counts, marker: { color: PALETTE[0] } }];
      layout.bargap = 0.05;
      break;
    }
    case "box":
      data = spec.series.map((s, i) => ({ type: "box", name: humanize(s.name), y: s.values.filter((v): v is number => num(v) !== null), marker: { color: PALETTE[i % PALETTE.length] }, boxpoints: false }));
      break;
    case "scatter": {
      const [a, b] = spec.series as [NonNullable<ChartSpec["series"][number]>, NonNullable<ChartSpec["series"][number]>];
      data = [{ type: "scatter", mode: "markers", name: `${humanize(a.name)} vs ${humanize(b.name)}`, x: a.values.map(num), y: b.values.map(num), marker: { color: PALETTE[0], size: 7, opacity: 0.75 } }];
      layout.xaxis = { title: { text: humanize(a.name) } };
      layout.yaxis = { title: { text: humanize(b.name) } };
      break;
    }
    default:
      return null;
  }
  layout.showlegend = spec.kind !== "scatter" && spec.kind !== "histogram" && data.length > 1;
  return { data, layout };
}

/** Plain-language summary for screen readers (first/last/min/max from the returned values only). */
export function describeChart(spec: ChartSpec): string {
  const s = spec.series[0];
  if (!s) return `${spec.title}: no data`;
  const vals = s.values.filter((v): v is number => v !== null);
  if (!vals.length) return `${spec.title}: no data`;
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const where = (v: number) => spec.labels[s.values.indexOf(v)];
  const base = `${spec.kind} chart "${spec.title}" with ${vals.length} points in ${spec.series.length} series.`;
  if (spec.kind === "bar" || spec.kind === "line") return `${base} Highest ${max}${where(max) ? ` at ${where(max)}` : ""}, lowest ${min}${where(min) ? ` at ${where(min)}` : ""}.`;
  return `${base} Range ${min} to ${max}.`;
}
