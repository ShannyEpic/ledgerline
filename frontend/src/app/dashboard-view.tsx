"use client";

import Link from "next/link";
import { useState } from "react";
import { TrendChart } from "@/components/trend-chart";
import { Card, Empty, ErrorNote, PageHeader, Spinner, Stat } from "@/components/ui";
import { api } from "@/lib/api";
import { formatValue, METRIC_LABELS, unitOf } from "@/lib/format";
import { useData } from "@/lib/use-data";

const COLUMNS = [
  "revenue",
  "ebitda",
  "ebitda_margin_pct",
  "gross_margin_pct",
  "cash_balance",
  "total_debt",
  "headcount",
];
const CHART_METRICS = [
  "revenue",
  "ebitda",
  "ebitda_margin_pct",
  "gross_margin_pct",
  "cash_balance",
  "total_debt",
  "arr",
  "headcount",
  "customer_count",
];

const pct = (x: number | null) => (x === null ? "—" : `${(x * 100).toFixed(1)}%`);

export function DashboardView() {
  const dash = useData(() => api.dashboard(), []);
  const [metric, setMetric] = useState("revenue");
  const [includePending, setIncludePending] = useState(false);
  const series = useData(() => api.series(metric, includePending), [metric, includePending]);

  if (dash.loading && !dash.data) return <Spinner />;
  const d = dash.data;

  return (
    <>
      <PageHeader
        title="Portfolio dashboard"
        subtitle="Latest reviewed value of each KPI across portfolio companies. Only human-approved values appear here."
      />
      <ErrorNote message={dash.error} />
      {d && (
        <>
          <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Stat label="Companies" value={d.stats.companies} />
            <Stat
              label="Documents"
              value={d.stats.documents}
              hint={`${d.stats.documents_needing_review} awaiting review`}
            />
            <Stat
              label="KPIs extracted"
              value={d.stats.kpis_extracted.toLocaleString()}
              hint={`${d.stats.kpis_reviewed.toLocaleString()} reviewed`}
            />
            <Stat
              label="Approved without edit"
              value={pct(d.stats.approved_without_edit_rate)}
              hint={`Citations verified: ${pct(d.stats.citation_verified_rate)}`}
            />
          </div>

          <Card className="mb-6 overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b border-line bg-slate-50 text-left text-xs uppercase tracking-wide text-muted">
                  <tr>
                    <th className="px-4 py-3 font-medium">Company</th>
                    {COLUMNS.map((c) => (
                      <th key={c} className="px-4 py-3 text-right font-medium">
                        {METRIC_LABELS[c]}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {d.rows.map((r) => (
                    <tr key={r.company_id} className="border-b border-line last:border-0 hover:bg-slate-50">
                      <td className="px-4 py-3">
                        <Link href={`/companies/${r.company_id}`} className="font-medium hover:text-brand">
                          {r.company_name}
                        </Link>
                        <div className="text-xs text-muted">{r.sector ?? "—"}</div>
                      </td>
                      {COLUMNS.map((c) => {
                        const cell = r.latest[c];
                        return (
                          <td key={c} className="px-4 py-3 text-right tabular-nums">
                            {cell ? (
                              <Link
                                href={`/review/${cell.document_id}?kpi=${cell.kpi_id}`}
                                title={`${cell.period_label} — view source`}
                                className="hover:text-brand"
                              >
                                {formatValue(cell.value, unitOf(c))}
                                <div className="text-[11px] text-muted">{cell.period_label}</div>
                              </Link>
                            ) : (
                              <span className="text-slate-300">—</span>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
              {d.rows.length === 0 && (
                <Empty>
                  No companies yet. <Link href="/companies" className="text-brand underline">Add one</Link>{" "}
                  and upload a report.
                </Empty>
              )}
            </div>
          </Card>

          <Card className="p-4">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-semibold">Trend across companies</h2>
              <div className="flex items-center gap-3">
                <label className="flex items-center gap-1.5 text-sm text-muted">
                  <input
                    type="checkbox"
                    checked={includePending}
                    onChange={(e) => setIncludePending(e.target.checked)}
                  />
                  Include unreviewed
                </label>
                <select
                  value={metric}
                  onChange={(e) => setMetric(e.target.value)}
                  className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm"
                >
                  {CHART_METRICS.map((m) => (
                    <option key={m} value={m}>
                      {METRIC_LABELS[m]}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {series.data && series.data.length > 0 ? (
              <TrendChart metric={metric} points={series.data} />
            ) : (
              <Empty>No {includePending ? "" : "reviewed "}values for {METRIC_LABELS[metric]} yet.</Empty>
            )}
          </Card>
        </>
      )}
    </>
  );
}
