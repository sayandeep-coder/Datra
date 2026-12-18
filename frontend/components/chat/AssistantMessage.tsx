"use client";

import { TriangleAlert } from "lucide-react";
import type { Artifact, Envelope, MessageStatusT } from "@/types/api";
import { Markdown } from "@/components/chat/Markdown";
import { ChartBlock } from "@/components/artifacts/ChartBlock";
import { DataTable } from "@/components/artifacts/DataTable";
import { KpiCards } from "@/components/artifacts/Kpis";
import { Sources } from "@/components/artifacts/Sources";
import { ArtifactBoundary } from "@/components/artifacts/ErrorBoundary";

const STATUS_NOTE: Partial<Record<MessageStatusT, string>> = {
  failed: "This answer could not be completed.",
  cancelled: "Generation was stopped. This answer is incomplete.",
  interrupted: "This answer was interrupted and is incomplete.",
};

/** Pulsing dot + short status, shown from the instant a question is sent until text starts to appear. */
export function Thinking({ label, stopping }: { label?: string; stopping?: boolean }) {
  return (
    <div className="flex items-center gap-gutter-sm text-body-md text-on-surface-variant" role="status" aria-live="polite">
      <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-primary motion-reduce:animate-none" aria-hidden />
      <span>{stopping ? "Stopping…" : (label ?? "Thinking…")}</span>
    </div>
  );
}

/** Placeholder while a chart/table is being prepared (like Claude / ChatGPT). */
function BlockSkeleton() {
  return (
    <div className="flex flex-col gap-gutter-md rounded-md bg-surface-container p-gutter-lg" aria-hidden>
      <div className="h-4 w-44 animate-pulse rounded-sm bg-surface-container-highest motion-reduce:animate-none" />
      <div className="flex h-48 items-end gap-gutter-md">
        {[55, 80, 40, 95, 65, 75].map((h, i) => (
          <div key={i} className="flex-1 animate-pulse rounded-sm bg-surface-container-highest motion-reduce:animate-none" style={{ height: `${h}%`, animationDelay: `${i * 90}ms` }} />
        ))}
      </div>
    </div>
  );
}

function TableSkeleton() {
  return (
    <div className="flex flex-col gap-gutter-md rounded-md bg-surface-container p-gutter-lg" aria-hidden>
      <div className="h-4 w-40 animate-pulse rounded-sm bg-surface-container-highest motion-reduce:animate-none" />
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="h-4 animate-pulse rounded-sm bg-surface-container-highest motion-reduce:animate-none" style={{ animationDelay: `${i * 90}ms`, width: `${100 - i * 8}%` }} />
      ))}
    </div>
  );
}

export function AssistantMessage({
  text,
  response,
  artifacts,
  status = "complete",
  statusLabel,
  streaming,
  skeletons,
  stopping,
  errorText,
  onFollowUp,
  followUpsDisabled,
}: {
  text: string;
  response?: Envelope | null;
  artifacts: Artifact[];
  status?: MessageStatusT;
  statusLabel?: string;
  streaming?: boolean;
  skeletons?: Array<"chart" | "table">;
  stopping?: boolean;
  errorText?: string;
  onFollowUp?: (q: string) => void;
  followUpsDisabled?: boolean;
}) {
  const metrics = response?.metrics ?? [];
  const showKpis = metrics.filter((m) => m.value !== null).length <= 4; // many metrics = noise; the table already has them
  const hasKpi = showKpis && metrics.some((m) => m.value !== null);
  const blocks = artifacts.filter((a) => !(a.kind === "chart" && a.spec.kind === "kpi" && (hasKpi || !showKpis)));
  const note = errorText ?? STATUS_NOTE[status];

  return (
    <article className="flex flex-col gap-gutter-lg" aria-label="Datra response" aria-busy={streaming || undefined}>
      {streaming && !text && <Thinking label={statusLabel} stopping={stopping} />}
      {text && (
        <div>
          <Markdown text={text} />
          {streaming && <span className="ml-1 inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-primary align-middle motion-reduce:animate-none" aria-hidden />}
        </div>
      )}
      {!streaming && showKpis && <KpiCards metrics={metrics} />}
      {blocks.map((a) => (
        <div key={a.id} className="animate-[fadeIn_300ms_ease-out] motion-reduce:animate-none">
          <ArtifactBoundary label={a.kind === "chart" ? "This chart" : "This table"}>
            {a.kind === "chart" ? (a.spec.kind === "kpi" ? <KpiFromChart spec={a.spec} /> : <ChartBlock spec={a.spec} />) : <DataTable spec={a.spec} />}
          </ArtifactBoundary>
        </div>
      ))}
      {skeletons?.map((k, i) => (k === "chart" ? <BlockSkeleton key={i} /> : <TableSkeleton key={i} />))}
      {note && (
        <p role="alert" className="flex items-start gap-gutter-sm rounded-md bg-surface-container p-gutter-md text-label-lg text-warning">
          <TriangleAlert size={16} className="mt-0.5 shrink-0" aria-hidden />
          {note}
        </p>
      )}
      {!streaming && response && <Sources response={response} />}
      {!streaming && response && response.follow_ups.length > 0 && onFollowUp && (
        <div className="flex flex-wrap items-center gap-gutter-sm" aria-label="Suggested follow-up questions">
          {response.follow_ups.map((q) => (
            <button
              key={q}
              type="button"
              disabled={followUpsDisabled}
              onClick={() => onFollowUp(q)}
              className="rounded-full bg-surface-container px-gutter-md py-gutter-sm text-left text-label-lg text-on-surface-variant transition-colors duration-state-change hover:bg-surface-container-high hover:text-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50"
            >
              {q}
            </button>
          ))}
        </div>
      )}
    </article>
  );
}

function KpiFromChart({ spec }: { spec: Extract<Artifact, { kind: "chart" }>["spec"] }) {
  const v = spec.series[0]?.values[0] ?? null;
  return <KpiCards metrics={[{ name: spec.labels[0] ?? spec.title, value: v, unit: spec.unit ?? null }]} />;
}
