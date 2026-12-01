// Typed client for the FastAPI backend. Requests go to /api/*, which next.config.ts
// rewrites to the backend (API_URL), so the browser never needs CORS.

export type DocumentStatus =
  | "uploaded"
  | "queued"
  | "processing"
  | "needs_review"
  | "reviewed"
  | "failed";
export type ReviewStatus = "pending" | "approved" | "edited" | "rejected";
export type Unit = "currency" | "percent" | "count";

export interface Company {
  id: number;
  name: string;
  sector: string | null;
  currency: string;
  created_at: string;
  document_count: number;
  pending_review: number;
}

export interface Doc {
  id: number;
  company_id: number;
  company_name: string | null;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: DocumentStatus;
  error: string | null;
  page_count: number;
  created_at: string;
  updated_at: string;
  kpi_count: number;
  pending_count: number;
  flagged_count: number;
}

export interface Page {
  number: number;
  label: string;
  text: string;
}

export interface Run {
  id: number;
  extractor: string;
  model: string | null;
  status: string;
  error: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  started_at: string;
  finished_at: string | null;
}

export interface KPI {
  id: number;
  document_id: number;
  company_id: number;
  metric: string;
  period_type: "month" | "quarter" | "year";
  period_end: string;
  period_label: string;
  unit: Unit;
  currency: string | null;
  value: number;
  extracted_value: number;
  source_page: number;
  source_quote: string;
  citation_verified: boolean;
  flags: string[];
  review_status: ReviewStatus;
  reviewer_note: string | null;
  reviewed_at: string | null;
  extracted_source_page: number | null;
  extracted_source_quote: string | null;
  citation_edited_at: string | null;
  /** [start, end) character offsets of the cited text in its page, when found. */
  quote_span: [number, number] | null;
}

export interface CitationCandidate {
  page: number;
  label: string;
  text: string;
  start: number;
  end: number;
  has_value: boolean;
  score: number;
}

export interface Metric {
  metric: string;
  label: string;
  unit: Unit;
  definition: string;
}

export interface DashboardCell {
  value: number;
  period_end: string;
  period_label: string;
  kpi_id: number;
  document_id: number;
}

export interface Dashboard {
  stats: {
    companies: number;
    documents: number;
    documents_needing_review: number;
    kpis_extracted: number;
    kpis_reviewed: number;
    citation_verified_rate: number | null;
    approved_without_edit_rate: number | null;
  };
  rows: {
    company_id: number;
    company_name: string;
    sector: string | null;
    latest: Record<string, DashboardCell>;
  }[];
}

export interface SeriesPoint {
  company_id: number;
  company_name: string;
  period_end: string;
  period_label: string;
  value: number;
  review_status: ReviewStatus;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { cache: "no-store", ...init });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, message);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  metrics: () => request<Metric[]>("/api/metrics"),
  dashboard: () => request<Dashboard>("/api/dashboard"),
  series: (metric: string, includePending = false) =>
    request<SeriesPoint[]>(
      `/api/kpis/series?metric=${metric}&include_pending=${includePending}`,
    ),

  companies: () => request<Company[]>("/api/companies"),
  company: (id: number) => request<Company>(`/api/companies/${id}`),
  createCompany: (body: { name: string; sector?: string; currency?: string }) =>
    request<Company>("/api/companies", json("POST", body)),
  deleteCompany: (id: number) =>
    request<void>(`/api/companies/${id}`, { method: "DELETE" }),
  companyKpis: (id: number, includePending = false) =>
    request<KPI[]>(`/api/companies/${id}/kpis?include_pending=${includePending}`),

  documents: (params: { company_id?: number; status?: string } = {}) => {
    const q = new URLSearchParams();
    if (params.company_id) q.set("company_id", String(params.company_id));
    if (params.status) q.set("status", params.status);
    return request<Doc[]>(`/api/documents?${q}`);
  },
  document: (id: number) => request<Doc>(`/api/documents/${id}`),
  pages: (id: number) => request<Page[]>(`/api/documents/${id}/pages`),
  runs: (id: number) => request<Run[]>(`/api/documents/${id}/runs`),
  documentKpis: (id: number) => request<KPI[]>(`/api/documents/${id}/kpis`),
  upload: (companyId: number, file: File) => {
    const form = new FormData();
    form.set("company_id", String(companyId));
    form.set("file", file);
    return request<Doc>("/api/documents", { method: "POST", body: form });
  },
  reextract: (id: number) =>
    request<Doc>(`/api/documents/${id}/reextract`, { method: "POST" }),
  deleteDocument: (id: number) =>
    request<void>(`/api/documents/${id}`, { method: "DELETE" }),
  approveVerified: (id: number) =>
    request<{ approved: number }>(`/api/documents/${id}/approve-verified`, {
      method: "POST",
    }),

  updateCitation: (kpiId: number, body: { source_page: number; source_quote: string }) =>
    request<KPI>(`/api/kpis/${kpiId}/citation`, json("PUT", body)),
  restoreCitation: (kpiId: number) =>
    request<KPI>(`/api/kpis/${kpiId}/citation`, { method: "DELETE" }),
  citationCandidates: (kpiId: number) =>
    request<CitationCandidate[]>(`/api/kpis/${kpiId}/citation-candidates`),
  recheckCitations: (docId: number) =>
    request<{ checked: number; verified: number; changed: number }>(
      `/api/documents/${docId}/recheck-citations`,
      { method: "POST" },
    ),

  review: (
    kpiId: number,
    body: { action: "approve" | "reject" | "edit" | "reset"; value?: number; note?: string },
  ) => request<KPI>(`/api/kpis/${kpiId}`, json("PATCH", body)),
};
