import { Database, FileText } from "lucide-react";
import type { Envelope } from "@/types/api";

/** Evidence and context behind an answer. Shows what the backend returned (source ids, summaries, filters, date range). */
export function Sources({ response }: { response: Envelope }) {
  const { evidence, context } = response;
  const filters = Object.entries(context?.filters ?? {}).filter(([, v]) => v !== null && v !== "");
  if (!evidence.length && !context?.date_range && !filters.length) return null;
  return (
    <details className="rounded-md bg-surface-container">
      <summary className="flex cursor-pointer list-none items-center gap-gutter-sm px-gutter-lg py-gutter-md text-label-lg text-on-surface-variant transition-colors duration-state-change hover:text-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
        <Database size={16} className="text-primary" aria-hidden />
        <span>Sources &amp; context ({evidence.length})</span>
      </summary>
      <div className="flex flex-col gap-gutter-md px-gutter-lg pb-gutter-lg pt-gutter-md">
        {(context?.date_range || filters.length > 0) && (
          <dl className="flex flex-wrap gap-x-gutter-xl gap-y-gutter-xs text-label-sm">
            {context?.date_range && (
              <div className="flex gap-gutter-xs">
                <dt className="text-on-surface-variant">Date range</dt>
                <dd className="text-on-surface">{context.date_range}</dd>
              </div>
            )}
            {filters.map(([k, v]) => (
              <div key={k} className="flex gap-gutter-xs">
                <dt className="text-on-surface-variant">{k.replace(/_/g, " ")}</dt>
                <dd className="text-on-surface">{String(v)}</dd>
              </div>
            ))}
          </dl>
        )}
        <ul className="flex flex-col gap-gutter-sm">
          {evidence.map((e) => (
            <li key={`${e.kind}:${e.id}`} className="flex items-start gap-gutter-sm">
              {e.kind === "document" ? <FileText size={14} className="mt-0.5 shrink-0 text-primary" aria-hidden /> : <Database size={14} className="mt-0.5 shrink-0 text-primary" aria-hidden />}
              <div className="min-w-0">
                <p className="break-all font-mono text-mono-sm text-on-surface-variant">{e.id}</p>
                <p className="text-label-sm text-on-surface">{e.summary}</p>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </details>
  );
}
