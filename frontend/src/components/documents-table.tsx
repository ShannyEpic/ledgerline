"use client";

import Link from "next/link";
import type { Doc } from "@/lib/api";
import { formatBytes, timeAgo } from "@/lib/format";
import { Empty, StatusBadge } from "./ui";

export function DocumentsTable({ docs, showCompany = true }: { docs: Doc[]; showCompany?: boolean }) {
  if (docs.length === 0) return <Empty>No documents yet.</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="border-b border-line bg-slate-50 text-left text-xs uppercase tracking-wide text-muted">
          <tr>
            <th className="px-4 py-3 font-medium">Document</th>
            {showCompany && <th className="px-4 py-3 font-medium">Company</th>}
            <th className="px-4 py-3 font-medium">Status</th>
            <th className="px-4 py-3 text-right font-medium">KPIs</th>
            <th className="px-4 py-3 text-right font-medium">To review</th>
            <th className="px-4 py-3 text-right font-medium">Uploaded</th>
          </tr>
        </thead>
        <tbody>
          {docs.map((d) => (
            <tr key={d.id} className="border-b border-line last:border-0 hover:bg-slate-50">
              <td className="px-4 py-3">
                <Link href={`/review/${d.id}`} className="font-medium hover:text-brand">
                  {d.filename}
                </Link>
                <div className="text-xs text-muted">
                  {d.content_type.includes("pdf") ? "PDF" : "Excel"} · {formatBytes(d.size_bytes)}
                  {d.page_count > 0 && ` · ${d.page_count} ${d.content_type.includes("pdf") ? "pages" : "sheets"}`}
                </div>
                {d.error && <div className="mt-1 text-xs text-red-700">{d.error}</div>}
              </td>
              {showCompany && (
                <td className="px-4 py-3">
                  <Link href={`/companies/${d.company_id}`} className="hover:text-brand">
                    {d.company_name}
                  </Link>
                </td>
              )}
              <td className="px-4 py-3">
                <StatusBadge status={d.status} />
              </td>
              <td className="px-4 py-3 text-right tabular-nums">{d.kpi_count || "—"}</td>
              <td className="px-4 py-3 text-right tabular-nums">
                {d.pending_count ? (
                  <span>
                    {d.pending_count}
                    {d.flagged_count > 0 && (
                      <span className="ml-1 text-xs text-amber-700">({d.flagged_count} flagged)</span>
                    )}
                  </span>
                ) : (
                  "—"
                )}
              </td>
              <td className="px-4 py-3 text-right text-muted">{timeAgo(d.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export const isBusy = (docs: Doc[]) =>
  docs.some((d) => d.status === "queued" || d.status === "processing");
