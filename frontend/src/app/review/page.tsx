"use client";

import { DocumentsTable, isBusy } from "@/components/documents-table";
import { Card, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";

export default function ReviewQueuePage() {
  const docs = useData(
    async () =>
      (await api.documents()).filter((d) =>
        ["needs_review", "queued", "processing", "failed"].includes(d.status),
      ),
    [],
    isBusy,
  );
  return (
    <>
      <PageHeader
        title="Review queue"
        subtitle="Every extracted value is checked by a person before it reaches the dashboard. Flagged values failed an automated check."
      />
      <ErrorNote message={docs.error} />
      <Card className="overflow-hidden">
        {docs.data ? <DocumentsTable docs={docs.data} /> : <Spinner />}
      </Card>
    </>
  );
}
