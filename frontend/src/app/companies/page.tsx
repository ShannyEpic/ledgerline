"use client";

import Link from "next/link";
import { useState } from "react";
import { Button, Card, Empty, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";

export default function CompaniesPage() {
  const companies = useData(() => api.companies(), []);
  const [name, setName] = useState("");
  const [sector, setSector] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api.createCompany({ name, sector: sector || undefined });
      setName("");
      setSector("");
      setError(null);
      companies.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <>
      <PageHeader title="Portfolio companies" />
      <ErrorNote message={error || companies.error} />
      <Card className="mb-6 p-4">
        <form onSubmit={create} className="flex flex-wrap items-center gap-3">
          <input
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Company name"
            className="min-w-56 flex-1 rounded-md border border-line px-3 py-1.5 text-sm"
          />
          <input
            value={sector}
            onChange={(e) => setSector(e.target.value)}
            placeholder="Sector (optional)"
            className="min-w-40 rounded-md border border-line px-3 py-1.5 text-sm"
          />
          <Button variant="primary" type="submit">
            Add company
          </Button>
        </form>
      </Card>
      <Card className="overflow-hidden">
        {!companies.data ? (
          <Spinner />
        ) : companies.data.length === 0 ? (
          <Empty>No companies yet.</Empty>
        ) : (
          <table className="w-full text-sm">
            <thead className="border-b border-line bg-slate-50 text-left text-xs uppercase tracking-wide text-muted">
              <tr>
                <th className="px-4 py-3 font-medium">Company</th>
                <th className="px-4 py-3 font-medium">Sector</th>
                <th className="px-4 py-3 text-right font-medium">Documents</th>
                <th className="px-4 py-3 text-right font-medium">KPIs awaiting review</th>
              </tr>
            </thead>
            <tbody>
              {companies.data.map((c) => (
                <tr key={c.id} className="border-b border-line last:border-0 hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <Link href={`/companies/${c.id}`} className="font-medium hover:text-brand">
                      {c.name}
                    </Link>
                  </td>
                  <td className="px-4 py-3 text-muted">{c.sector ?? "—"}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{c.document_count}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{c.pending_review || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  );
}
