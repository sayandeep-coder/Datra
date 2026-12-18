"use client";

import { useState } from "react";
import { Check, Copy, Download } from "lucide-react";
import type { TableData } from "@/types/api";
import { formatCell, humanize, tableToCsv } from "@/lib/format";

export function DataTable({ spec }: { spec: TableData }) {
  const [copied, setCopied] = useState(false);
  const csv = () => tableToCsv(spec.columns, spec.rows);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(csv());
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard unavailable */
    }
  };
  const download = () => {
    const url = URL.createObjectURL(new Blob([csv()], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${spec.title.replace(/[^\w-]+/g, "_") || "table"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="flex flex-col gap-gutter-sm" aria-label={spec.title}>
      <div className="flex items-center justify-between gap-gutter-md">
        <h3 className="font-title text-title-md text-on-surface">{humanize(spec.title)}</h3>
        <div className="flex gap-gutter-xs">
          <button type="button" onClick={copy} className="btn-secondary !px-gutter-md !py-gutter-xs" aria-label={`Copy ${spec.title} as CSV`}>
            {copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
            <span className="text-label-sm">{copied ? "Copied" : "Copy"}</span>
          </button>
          <button type="button" onClick={download} className="btn-secondary !px-gutter-md !py-gutter-xs" aria-label={`Download ${spec.title} as CSV`}>
            <Download size={14} aria-hidden />
            <span className="text-label-sm">CSV</span>
          </button>
        </div>
      </div>
      <div className="w-full overflow-x-auto rounded-md bg-surface-container">
        <table className="w-full border-collapse text-left">
          <thead className=" bg-surface-container-high">
            <tr>
              {spec.columns.map((c, i) => (
                <th key={c} scope="col" className={`whitespace-nowrap px-gutter-lg py-gutter-md text-label-sm text-on-surface-variant ${typeof spec.rows[0]?.[i] === "number" ? "text-right" : ""}`}>
                  {humanize(c)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="">
            {spec.rows.map((row, i) => (
              <tr key={i} className="transition-colors duration-state-change hover:bg-surface-container-high">
                {row.map((cell, j) => (
                  <td key={j} className={`px-gutter-lg py-gutter-md text-body-md text-on-surface ${typeof cell === "number" ? "text-right tabular-nums" : ""}`}>
                    {formatCell(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {spec.truncated && (
        <p className="text-label-sm text-warning">
          Showing {spec.rows.length} of {spec.total_rows} rows.
        </p>
      )}
    </section>
  );
}
