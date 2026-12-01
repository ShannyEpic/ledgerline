"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Card, Empty, ErrorNote, Spinner, StatusBadge } from "@/components/ui";
import { api, type KPI, type Page } from "@/lib/api";
import { FLAG_TEXT, formatValue, METRIC_LABELS, METRIC_ORDER } from "@/lib/format";
import { useData } from "@/lib/use-data";

function escapeRegExp(s: string) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Render page text with the cited quote highlighted (whitespace-insensitive match). */
function PageText({ page, quote }: { page: Page; quote: string | null }) {
  const markRef = useRef<HTMLElement>(null);
  const parts = useMemo(() => {
    if (!quote) return null;
    const words = quote.trim().split(/\s+/).map(escapeRegExp);
    if (!words.length) return null;
    const m = new RegExp(words.join("\\s+"), "i").exec(page.text);
    if (!m) return null;
    return [page.text.slice(0, m.index), m[0], page.text.slice(m.index + m[0].length)];
  }, [page.text, quote]);

  useEffect(() => {
    markRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [parts]);

  return (
    <pre className="whitespace-pre-wrap break-words font-mono text-[12.5px] leading-relaxed text-slate-800">
      {parts ? (
        <>
          {parts[0]}
          <mark ref={markRef} className="quote">
            {parts[1]}
          </mark>
          {parts[2]}
        </>
      ) : (
        page.text || <span className="text-muted">(empty page)</span>
      )}
    </pre>
  );
}

function EditForm({ initial, onDone }: { initial: number; onDone: (v: number | null) => void }) {
  const [draft, setDraft] = useState(String(initial));
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const v = Number(draft.replace(/[,$\s]/g, ""));
        onDone(draft.trim() && Number.isFinite(v) ? v : null);
      }}
      onClick={(e) => e.stopPropagation()}
      className="flex items-center gap-1"
    >
      <input
        autoFocus
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => e.key === "Escape" && onDone(null)}
        className="w-36 rounded border border-line px-2 py-1 text-right text-sm tabular-nums"
      />
      <Button type="submit" variant="primary" className="px-2 py-1">
        Save
      </Button>
    </form>
  );
}

function KpiRow({
  kpi,
  selected,
  editing,
  onSelect,
  onAction,
  onEditDone,
}: {
  kpi: KPI;
  selected: boolean;
  editing: boolean;
  onSelect: () => void;
  onAction: (action: "approve" | "reject" | "reset" | "edit") => void;
  onEditDone: (value: number | null) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (selected) ref.current?.scrollIntoView({ block: "nearest" });
  }, [selected]);

  const decided = kpi.review_status !== "pending";
  return (
    <div
      ref={ref}
      onClick={onSelect}
      className={`cursor-pointer border-l-2 px-4 py-3 transition ${
        selected ? "border-brand bg-emerald-50/50" : "border-transparent hover:bg-slate-50"
      } ${decided && !selected ? "opacity-70" : ""}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="font-medium">{METRIC_LABELS[kpi.metric] ?? kpi.metric}</span>
            {kpi.citation_verified ? (
              <span title="Quote found on the cited page and contains the number" className="text-xs text-emerald-700">
                ✓ cited
              </span>
            ) : (
              <span className="text-xs text-amber-700">⚠ unverified</span>
            )}
          </div>
          <div className="text-xs text-muted">
            {kpi.period_label} · p.{kpi.source_page}
          </div>
        </div>
        <div className="text-right">
          {editing ? (
            <EditForm initial={kpi.value} onDone={onEditDone} />
          ) : (
            <div className="font-semibold tabular-nums">{formatValue(kpi.value, kpi.unit, false)}</div>
          )}
          {kpi.review_status === "edited" && (
            <div className="text-xs text-muted line-through tabular-nums">
              {formatValue(kpi.extracted_value, kpi.unit, false)}
            </div>
          )}
        </div>
      </div>
      {kpi.flags.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {kpi.flags.map((f) => (
            <span key={f} className="rounded bg-amber-50 px-1.5 py-0.5 text-[11px] text-amber-800">
              {FLAG_TEXT[f] ?? f}
            </span>
          ))}
        </div>
      )}
      {selected && (
        <div className="mt-2 flex items-center justify-between gap-2" onClick={(e) => e.stopPropagation()}>
          <StatusBadge status={kpi.review_status} />
          <div className="flex gap-1">
            {decided ? (
              <Button variant="ghost" onClick={() => onAction("reset")}>
                Undo
              </Button>
            ) : (
              <>
                <Button onClick={() => onAction("edit")} title="e">
                  Edit
                </Button>
                <Button variant="danger" onClick={() => onAction("reject")} title="r">
                  Reject
                </Button>
                <Button variant="primary" onClick={() => onAction("approve")} title="a">
                  Approve
                </Button>
              </>
            )}
          </div>
        </div>
      )}
      {!selected && decided && (
        <div className="mt-1">
          <StatusBadge status={kpi.review_status} />
        </div>
      )}
    </div>
  );
}

export function ReviewView() {
  const id = Number(useParams<{ id: string }>().id);
  const initialKpi = Number(useSearchParams().get("kpi")) || null;

  const doc = useData(() => api.document(id), [id], (d) =>
    ["queued", "processing"].includes(d.status),
  );
  const pages = useData(() => api.pages(id), [id, doc.data?.page_count]);
  const kpis = useData(() => api.documentKpis(id), [id, doc.data?.status]);
  const runs = useData(() => api.runs(id), [id, doc.data?.status]);

  const [chosenId, setSelectedId] = useState<number | null>(initialKpi);
  const [editingId, setEditingId] = useState<number | null>(null);
  // A page tab the reviewer clicked, remembered only while the same KPI stays selected.
  const [manualPage, setManualPage] = useState<{ kpi: number | null; page: number } | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Sort: flagged/unverified pending first, then by period and taxonomy order.
  const ordered = useMemo(() => {
    const list = kpis.data ?? [];
    const rank = (k: KPI) => (k.review_status !== "pending" ? 2 : k.flags.length || !k.citation_verified ? 0 : 1);
    return [...list].sort(
      (a, b) =>
        rank(a) - rank(b) ||
        a.period_end.localeCompare(b.period_end) ||
        METRIC_ORDER.indexOf(a.metric) - METRIC_ORDER.indexOf(b.metric),
    );
  }, [kpis.data]);

  const selected = ordered.find((k) => k.id === chosenId) ?? ordered[0] ?? null;
  const selectedId = selected?.id ?? null;
  const pageNum =
    manualPage && manualPage.kpi === selectedId ? manualPage.page : (selected?.source_page ?? 1);
  const setPageNum = (page: number) => setManualPage({ kpi: selectedId, page });

  const act = useCallback(
    async (kpi: KPI, action: "approve" | "reject" | "reset" | "edit", value?: number) => {
      try {
        const updated = await api.review(kpi.id, { action, value });
        kpis.setData((prev) => prev?.map((k) => (k.id === updated.id ? updated : k)));
        setError(null);
        doc.reload();
        if (action !== "reset") {
          // advance to the next pending value
          const idx = ordered.findIndex((k) => k.id === kpi.id);
          const next = ordered.slice(idx + 1).find((k) => k.review_status === "pending");
          if (next) setSelectedId(next.id);
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      }
    },
    [kpis, doc, ordered],
  );

  // Keyboard: j/k move, a approve, r reject, e edit, u undo.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (editingId || (e.target as HTMLElement).closest("input,textarea,select")) return;
      const idx = ordered.findIndex((k) => k.id === selectedId);
      if (e.key === "j" || e.key === "ArrowDown") {
        e.preventDefault();
        const n = ordered[Math.min(idx + 1, ordered.length - 1)];
        if (n) setSelectedId(n.id);
      } else if (e.key === "k" || e.key === "ArrowUp") {
        e.preventDefault();
        const n = ordered[Math.max(idx - 1, 0)];
        if (n) setSelectedId(n.id);
      } else if (selected && e.key === "a" && selected.review_status === "pending") act(selected, "approve");
      else if (selected && e.key === "r" && selected.review_status === "pending") act(selected, "reject");
      else if (selected && e.key === "e" && selected.review_status === "pending") setEditingId(selected.id);
      else if (selected && e.key === "u" && selected.review_status !== "pending") act(selected, "reset");
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ordered, selectedId, selected, editingId, act]);

  if (doc.error) return <ErrorNote message={doc.error} />;
  if (!doc.data) return <Spinner />;
  const d = doc.data;
  const page = pages.data?.find((p) => p.number === pageNum);
  const pendingCount = (kpis.data ?? []).filter((k) => k.review_status === "pending").length;
  const lastRun = runs.data?.at(-1);

  async function approveVerified() {
    const r = await api.approveVerified(id);
    await kpis.reload();
    doc.reload();
    setError(r.approved ? null : "No clean, citation-verified values left to approve.");
  }

  return (
    <>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="text-sm text-muted">
            <Link href={`/companies/${d.company_id}`} className="hover:text-brand">
              {d.company_name}
            </Link>{" "}
            / <Link href="/review" className="hover:text-brand">Review</Link>
          </div>
          <h1 className="flex items-center gap-3 text-xl font-semibold">
            {d.filename} <StatusBadge status={d.status} />
          </h1>
          {lastRun && (
            <div className="mt-1 text-xs text-muted">
              Extracted by {lastRun.model ?? lastRun.extractor}
              {lastRun.input_tokens != null &&
                ` · ${lastRun.input_tokens.toLocaleString()} in / ${lastRun.output_tokens?.toLocaleString()} out tokens`}
            </div>
          )}
        </div>
        <div className="flex gap-2">
          <a href={`/api/documents/${id}/file`} target="_blank" rel="noreferrer">
            <Button>Open original</Button>
          </a>
          <Button
            onClick={async () => {
              await api.reextract(id);
              doc.reload();
            }}
            disabled={d.status === "processing" || d.status === "queued"}
          >
            Re-extract
          </Button>
          <Button variant="primary" onClick={approveVerified} disabled={!pendingCount}>
            Approve all verified
          </Button>
        </div>
      </div>
      <ErrorNote message={error || (d.status === "failed" ? d.error : null)} />

      {d.status === "queued" || d.status === "processing" ? (
        <Card>
          <Empty>
            <div className="mb-3 flex justify-center">
              <div className="h-6 w-6 animate-spin rounded-full border-2 border-line border-t-brand" />
            </div>
            Extracting KPIs… this page updates automatically.
          </Empty>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_400px]">
          <Card className="flex max-h-[calc(100vh-180px)] min-h-96 flex-col overflow-hidden">
            <div className="flex gap-1 overflow-x-auto border-b border-line px-2 py-2">
              {(pages.data ?? []).map((p) => (
                <button
                  key={p.number}
                  onClick={() => setPageNum(p.number)}
                  className={`whitespace-nowrap rounded px-2.5 py-1 text-xs font-medium ${
                    p.number === pageNum ? "bg-sidebar text-white" : "text-muted hover:bg-slate-100"
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>
            <div className="flex-1 overflow-auto p-4">
              {page ? (
                <PageText
                  page={page}
                  quote={selected && selected.source_page === page.number ? selected.source_quote : null}
                />
              ) : (
                <Spinner />
              )}
            </div>
            {selected && (
              <div className="border-t border-line bg-slate-50 px-4 py-2 text-xs text-muted">
                <span className="font-medium text-ink">Cited:</span> “{selected.source_quote}”
              </div>
            )}
          </Card>

          <Card className="flex max-h-[calc(100vh-180px)] flex-col overflow-hidden">
            <div className="border-b border-line px-4 py-3">
              <div className="flex items-center justify-between">
                <h2 className="font-semibold">Extracted KPIs</h2>
                <span className="text-xs text-muted">
                  {pendingCount} of {kpis.data?.length ?? 0} to review
                </span>
              </div>
              <div className="mt-1 text-[11px] text-muted">
                <kbd>j</kbd>/<kbd>k</kbd> move · <kbd>a</kbd> approve · <kbd>r</kbd> reject ·{" "}
                <kbd>e</kbd> edit · <kbd>u</kbd> undo
              </div>
            </div>
            <div className="flex-1 divide-y divide-line overflow-auto">
              {ordered.length === 0 && <Empty>No KPIs were extracted from this document.</Empty>}
              {ordered.map((k, i) => (
                <Fragment key={k.id}>
                  {i > 0 && ordered[i - 1].review_status === "pending" && k.review_status !== "pending" && (
                    <div className="bg-slate-50 px-4 py-1.5 text-[11px] font-medium uppercase tracking-wide text-muted">
                      Reviewed
                    </div>
                  )}
                  <KpiRow
                    kpi={k}
                    selected={k.id === selectedId}
                    editing={k.id === editingId}
                    onSelect={() => setSelectedId(k.id)}
                    onAction={(a) => (a === "edit" ? setEditingId(k.id) : act(k, a))}
                    onEditDone={(v) => {
                      setEditingId(null);
                      if (v !== null) act(k, "edit", v);
                    }}
                  />
                </Fragment>
              ))}
            </div>
          </Card>
        </div>
      )}
    </>
  );
}
