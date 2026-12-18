import type { Metric } from "@/types/api";
import { formatValue, friendlyMetricName } from "@/lib/format";

export function KpiCards({ metrics }: { metrics: Metric[] }) {
  const shown = metrics.filter((m) => m.value !== null).slice(0, 6);
  if (!shown.length) return null;
  return (
    <div className="grid grid-cols-1 items-stretch gap-gutter-md sm:grid-cols-2 lg:grid-cols-3" role="list" aria-label="Key figures">
      {shown.map((m) => (
        <article key={m.name} role="listitem" className="flex h-full flex-col gap-gutter-sm rounded-md bg-surface-container p-gutter-lg">
          <h3 className="text-label-sm text-on-surface-variant">{friendlyMetricName(m.name)}</h3>
          <p className="font-headline text-headline-lg tabular-nums text-on-surface">{formatValue(m.value, m.unit)}</p>
          {m.description && <p className="text-label-sm text-on-surface-variant">{m.description}</p>}
        </article>
      ))}
    </div>
  );
}
