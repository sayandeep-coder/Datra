import { describe, expect, it } from "vitest";
import { buildFigure, describeChart, isPlottable } from "@/lib/chart";
import { dateGroup, formatValue, tableToCsv } from "@/lib/format";
import { parseArtifacts } from "@/lib/api";
import { safeUrl } from "@/components/chat/Markdown";
import type { ChartSpec } from "@/types/api";

const bar: ChartSpec = { kind: "bar", title: "By day", x: { label: "day", type: "category" }, y: { label: "minutes", type: "numeric" }, labels: ["Mon", "Tue"], series: [{ name: "minutes", values: [19, 21] }] };

describe("formatting", () => {
  it("formats units without altering values", () => {
    expect(formatValue(20.09, "minutes")).toBe("20.09 minutes");
    expect(formatValue(12.5, "%")).toBe("12.5%");
    expect(formatValue(null, "x")).toBe("—");
    expect(formatValue(1234567, "INR")).toBe("₹12,34,567");
  });
  it("groups history by date", () => {
    const now = new Date(2026, 11, 18, 12);
    expect(dateGroup(new Date(2026, 11, 18, 1).toISOString(), now)).toBe("Today");
    expect(dateGroup(new Date(2026, 11, 17, 23).toISOString(), now)).toBe("Yesterday");
    expect(dateGroup(new Date(2026, 11, 12).toISOString(), now)).toBe("Previous 7 days");
    expect(dateGroup(new Date(2026, 5, 1).toISOString(), now)).toBe("Older");
  });
  it("neutralises CSV formula injection and quotes", () => {
    expect(tableToCsv(["a"], [["=SUM(A1)"], ['x,"y"']])).toBe("a\r\n'=SUM(A1)\r\n\"x,\"\"y\"\"\"");
  });
});

describe("charts", () => {
  it("builds figures only from returned values", () => {
    const f = buildFigure(bar)!;
    expect(f.data[0]).toMatchObject({ type: "bar", x: ["Mon", "Tue"], y: [19, 21] });
  });
  it("histogram uses bin edges, scatter uses two series", () => {
    const h = buildFigure({ kind: "histogram", title: "h", labels: ["0", "5", "10"], series: [{ name: "count", values: [3, 4] }] })!;
    expect(h.data[0]).toMatchObject({ x: ["0–5", "5–10"], y: [3, 4] });
    const s = buildFigure({ kind: "scatter", title: "s", labels: [], series: [{ name: "a", values: [1, 2] }, { name: "b", values: [3, 4] }] })!;
    expect(s.data[0]).toMatchObject({ mode: "markers", x: [1, 2], y: [3, 4] });
  });
  it("refuses empty / kpi / map specs", () => {
    expect(isPlottable({ ...bar, series: [] })).toBe(false);
    expect(buildFigure({ ...bar, kind: "kpi" })).toBeNull();
    expect(buildFigure({ ...bar, series: [{ name: "m", values: [null, null] }] })).toBeNull();
  });
  it("describes charts for screen readers", () => {
    expect(describeChart(bar)).toContain("Highest 21 at Tue");
  });
});

describe("safety", () => {
  it("allows only http, https and mailto links", () => {
    expect(safeUrl("https://example.com/a")).toBe("https://example.com/a");
    expect(safeUrl("javascript:alert(1)")).toBe("");
    expect(safeUrl("data:text/html,x")).toBe("");
  });
  it("drops malformed artifacts but keeps valid ones", () => {
    const good = { id: "m:chart:0", kind: "chart", spec: bar };
    const out = parseArtifacts([good, { id: "x", kind: "chart", spec: { kind: "pie" } }, { id: "y", kind: "script", spec: {} }, "junk"]);
    expect(out.map((a) => a.id)).toEqual(["m:chart:0"]);
  });
});
