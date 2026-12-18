"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { ChartSpec } from "@/types/api";
import { buildFigure, describeChart } from "@/lib/chart";

/** Interactive Plotly chart, loaded lazily on the client only. Plots exactly the validated spec; no generated code is run. */
export function ChartBlock({ spec }: { spec: ChartSpec }) {
  const el = useRef<HTMLDivElement>(null);
  const figure = useMemo(() => buildFigure(spec), [spec]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    const node = el.current;
    if (!node || !figure) return;
    let cancelled = false;
    let drawn = false; // Plotly may only be resized once the plot exists and is visible
    let plotly: { react: (...a: unknown[]) => Promise<unknown>; purge: (n: HTMLElement) => void; Plots: { resize: (n: HTMLElement) => unknown } } | null = null;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    void import("plotly.js-cartesian-dist-min")
      .then((m) => {
        if (cancelled) return;
        plotly = ((m as { default?: unknown }).default ?? m) as NonNullable<typeof plotly>;
        const layout = {
          paper_bgcolor: "rgba(0,0,0,0)",
          plot_bgcolor: "rgba(0,0,0,0)",
          font: { family: "Poppins, sans-serif", size: 11, color: "#A7ABB3" },
          margin: { l: 56, r: 16, t: 8, b: 44 },
          legend: { orientation: "h", y: -0.25 },
          hoverlabel: { bgcolor: "#22262C", bordercolor: "#2B3038", font: { color: "#E2E5EE" } },
          transition: reduced ? undefined : { duration: 200 },
          ...figure.layout,
          xaxis: { gridcolor: "#2B3038", zerolinecolor: "#2B3038", automargin: true, ...(figure.layout.xaxis as object) },
          yaxis: { gridcolor: "#2B3038", zerolinecolor: "#2B3038", automargin: true, ...(figure.layout.yaxis as object) },
        };
        return plotly.react(node, figure.data, layout, { responsive: true, displaylogo: false, displayModeBar: false });
      })
      .then(() => {
        drawn = true;
        if (!cancelled) setState("ready");
      })
      .catch(() => !cancelled && setState("error"));
    const ro = new ResizeObserver(() => {
      if (!drawn || cancelled || !plotly || !node.isConnected || node.clientWidth === 0 || node.clientHeight === 0) return;
      try {
        void Promise.resolve(plotly.Plots.resize(node)).catch(() => undefined);
      } catch {
        /* the plot was removed meanwhile */
      }
    });
    ro.observe(node);
    return () => {
      cancelled = true;
      drawn = false;
      ro.disconnect();
      if (plotly) plotly.purge(node);
    };
  }, [figure]);

  if (!figure) {
    return <p className="rounded-md bg-surface-container p-gutter-lg text-label-sm text-on-surface-variant">No data points to chart for “{spec.title}”.</p>;
  }
  return (
    <article className="flex flex-col gap-gutter-md rounded-md bg-surface-container p-gutter-lg">
      <header>
        <h3 className="font-title text-title-md text-on-surface">{spec.title}</h3>
        {spec.notes && <p className="text-label-sm text-on-surface-variant">{spec.notes}</p>}
      </header>
      <div className="relative h-64 w-full" role="img" aria-label={describeChart(spec)}>
        <div ref={el} className="h-full w-full" />
        {state === "loading" && <div className="absolute inset-0 animate-pulse rounded bg-surface-container-high motion-reduce:animate-none" aria-hidden="true" />}
        {state === "error" && <p className="absolute inset-0 flex items-center justify-center text-label-sm text-on-surface-variant">The chart could not be loaded.</p>}
      </div>
    </article>
  );
}
