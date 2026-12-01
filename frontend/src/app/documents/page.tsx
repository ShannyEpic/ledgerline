"use client";

import { DocumentsTable, isBusy } from "@/components/documents-table";
import { Card, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { UploadBox } from "@/components/upload-box";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";

export default function DocumentsPage() {
  const companies = useData(() => api.companies(), []);
  const docs = useData(() => api.documents(), [], isBusy);

  return (
    <>
      <PageHeader
        title="Documents"
        subtitle="Upload board packs, management accounts and KPI workbooks. Extraction runs in the background."
      />
      <ErrorNote message={docs.error || companies.error} />
      <UploadBox companies={companies.data ?? []} onUploaded={docs.reload} />
      <Card className="overflow-hidden">
        {docs.data ? <DocumentsTable docs={docs.data} /> : <Spinner />}
      </Card>
    </>
  );
}
