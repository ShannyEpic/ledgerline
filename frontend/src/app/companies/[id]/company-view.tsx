"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { DocumentsTable, isBusy } from "@/components/documents-table";
import { Button, Card, Empty, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { UploadBox } from "@/components/upload-box";
import { api, type KPI } from "@/lib/api";
import { formatValue, METRIC_LABELS, METRIC_ORDER } from "@/lib/format";
import { useData } from "@/lib/use-data";

/** Metrics as rows, periods as columns — the layout a PE analyst would build in Excel. */
function KpiMatrix({ kpis }: { kpis: KPI[] }) {
  const periods = [...new Map(kpis.map((k) => [k.period_end, k.period_label])).entries()].sort(
    ([a], [b]) => a.localeCompare(b),
  );
  const cell = new Map<string, KPI>();
  for (const k of kpis) {
    const key = `${k.metric}|${k.period_end}`;
    const prev = cell.get(key);
    // Prefer reviewed values over pending when two documents report the same period.
    if (!prev || prev.review_status === "pending") cell.set(key, k);
  }
  const metrics = METRIC_ORDER.filter((m) => kpis.some((k) => k.metric === m));
  if (!metrics.length) return <Empty>No KPIs yet.</Empty>;

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="border-b border-line bg-slate-50 text-xs uppercase tracking-wide text-muted">
          <tr>
            <th className="sticky left-0 bg-slate-50 px-4 py-3 text-left font-medium">Metric</th>
            {periods.map(([end, label]) => (
              <th key={end} className="whitespace-nowrap px-4 py-3 text-right font-medium">
                {label}
                <div className="font-normal normal-case text-[11px]">{end}</div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {metrics.map((m) => (
            <tr key={m} className="border-b border-line last:border-0">
              <td className="sticky left-0 whitespace-nowrap bg-surface px-4 py-2.5 font-medium">
                {METRIC_LABELS[m]}
              </td>
              {periods.map(([end]) => {
                const k = cell.get(`${m}|${end}`);
                return (
                  <td key={end} className="px-4 py-2.5 text-right tabular-nums">
                    {k ? (
                      <Link
                        href={`/review/${k.document_id}?kpi=${k.id}`}
                        className={`hover:text-brand ${k.review_status === "pending" ? "text-muted italic" : ""}`}
                        title={k.review_status === "pending" ? "Not yet reviewed" : k.source_quote}
                      >
                        {formatValue(k.value, k.unit)}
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
    </div>
  );
}

export function CompanyView() {
  const id = Number(useParams<{ id: string }>().id);
  const router = useRouter();
  const [includePending, setIncludePending] = useState(false);
  const company = useData(() => api.company(id), [id]);
  const docs = useData(() => api.documents({ company_id: id }), [id], isBusy);
  const kpis = useData(() => api.companyKpis(id, includePending), [id, includePending]);

  if (company.error) return <ErrorNote message={company.error} />;
  if (!company.data) return <Spinner />;
  const c = company.data;

  async function remove() {
    if (!confirm(`Delete ${c.name} and all of its documents and KPIs?`)) return;
    await api.deleteCompany(id);
    router.push("/companies");
  }

  return (
    <>
      <PageHeader
        title={c.name}
        subtitle={`${c.sector ?? "No sector"} · ${c.document_count} documents`}
        actions={
          <>
            <a href={`/api/companies/${id}/export.csv`}>
              <Button>Export CSV</Button>
            </a>
            <Button variant="danger" onClick={remove}>
              Delete
            </Button>
          </>
        }
      />
      <Card className="mb-6 overflow-hidden">
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <h2 className="font-semibold">KPIs by period</h2>
          <label className="flex items-center gap-1.5 text-sm text-muted">
            <input
              type="checkbox"
              checked={includePending}
              onChange={(e) => setIncludePending(e.target.checked)}
            />
            Include unreviewed (italic)
          </label>
        </div>
        {kpis.data ? <KpiMatrix kpis={kpis.data} /> : <Spinner />}
      </Card>
      <h2 className="mb-3 font-semibold">Documents</h2>
      <UploadBox companies={[c]} fixedCompanyId={id} onUploaded={docs.reload} />
      <Card className="overflow-hidden">
        {docs.data ? <DocumentsTable docs={docs.data} showCompany={false} /> : <Spinner />}
      </Card>
    </>
  );
}
