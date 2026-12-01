"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Card, Empty, ErrorNote, Spinner, StatusBadge } from "@/components/ui";
import { api, type CitationCandidate, type KPI, type Page } from "@/lib/api";
import { FLAG_TEXT, formatValue, METRIC_LABELS, METRIC_ORDER } from "@/lib/format";
import { useData } from "@/lib/use-data";

type Highlight = { start: number; end: number; kind: "quote" | "candidate"; active?: boolean };
type CitationDraft = { kpiId: number; page: number; quote: string };

/** The API counts characters as Unicode code points; JS strings index UTF-16 units. */
function toUtf16Index(text: string, codePoint: number): number {
  if (!/[\uD800-\uDFFF]/.test(text)) return codePoint;
  let i = 0;
  for (let n = 0; n < codePoint && i < text.length; n++) {
    const c = text.charCodeAt(i);
    i += c >= 0xd800 && c <= 0xdbff ? 2 : 1;
  }
  return i;
}

/**
 * Page text with highlights: the cited quote (yellow) and, when the quote wasn't found,
 * related lines (blue). Selecting text reports it so it can become the citation.
 */
function PageText({
  page,
  highlights,
  onSelectText,
}: {
  page: Page;
  highlights: Highlight[];
  onSelectText: (text: string) => void;
}) {
  const preRef = useRef<HTMLPreElement>(null);
  const focusRef = useRef<HTMLElement>(null);

  const segments = useMemo(() => {
    const text = page.text;
    const valid = highlights
      .map((h) => ({ ...h, start: toUtf16Index(text, h.start), end: toUtf16Index(text, h.end) }))
      .filter((h) => h.start >= 0 && h.end <= text.length && h.end > h.start)
      // The quote wins over any candidate it overlaps.
      .sort((a, b) => (a.kind === b.kind ? a.start - b.start : a.kind === "quote" ? -1 : 1));
    const kept: Highlight[] = [];
    for (const h of valid) {
      if (!kept.some((k) => h.start < k.end && k.start < h.end)) kept.push(h);
    }
    kept.sort((a, b) => a.start - b.start);
    const out: { text: string; h?: Highlight }[] = [];
    let pos = 0;
    for (const h of kept) {
      if (h.start > pos) out.push({ text: text.slice(pos, h.start) });
      out.push({ text: text.slice(h.start, h.end), h });
      pos = h.end;
    }
    if (pos < text.length) out.push({ text: text.slice(pos) });
    return out;
  }, [page.text, highlights]);

  let focusIdx = segments.findIndex((s) => s.h?.kind === "quote");
  if (focusIdx < 0) focusIdx = segments.findIndex((s) => s.h?.active);
  if (focusIdx < 0) focusIdx = segments.findIndex((s) => s.h);
  const focusKey = focusIdx >= 0 ? `${page.number}:${segments[focusIdx].h?.start}` : null;

  useEffect(() => {
    if (focusKey) focusRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focusKey]);

  return (
    <pre
      ref={preRef}
      onMouseUp={() => {
        const sel = window.getSelection();
        if (!sel || sel.isCollapsed || !sel.rangeCount || !preRef.current) return;
        if (!preRef.current.contains(sel.getRangeAt(0).commonAncestorContainer)) return;
        const text = sel.toString().replace(/\s+/g, " ").trim();
        if (text.length >= 2) onSelectText(text);
      }}
      className="whitespace-pre-wrap break-words font-mono text-[12.5px] leading-relaxed text-slate-800 selection:bg-emerald-200"
    >
      {page.text
        ? segments.map((s, i) =>
            s.h ? (
              <mark
                key={i}
                ref={i === focusIdx ? focusRef : undefined}
                className={s.h.kind === "quote" ? "quote" : `candidate${s.h.active ? " active" : ""}`}
              >
                {s.text}
              </mark>
            ) : (
              <Fragment key={i}>{s.text}</Fragment>
            ),
          )
        : <span className="text-muted">(empty page)</span>}
    </pre>
  );
}

function citationStatus(kpi: KPI): { label: string; tone: string } {
  if (kpi.flags.includes("citation_not_found"))
    return { label: "Quote not found in document", tone: "bg-amber-50 text-amber-800" };
  if (kpi.flags.includes("value_not_in_quote"))
    return { label: "Number not in quote", tone: "bg-amber-50 text-amber-800" };
  if (kpi.citation_edited_at) return { label: "Set by reviewer", tone: "bg-sky-50 text-sky-800" };
  return { label: "Found on page", tone: "bg-emerald-50 text-emerald-800" };
}

/** The cited text for the selected value, and the tools to fix it. */
function CitationPanel({
  kpi,
  pages,
  draft,
  candidates,
  activeCandidate,
  busy,
  error,
  onDraft,
  onSave,
  onRestore,
  onShowCandidate,
}: {
  kpi: KPI;
  pages: Page[];
  draft: CitationDraft | null;
  candidates: CitationCandidate[] | null;
  activeCandidate: number | null;
  busy: boolean;
  error: string | null;
  onDraft: (d: CitationDraft | null) => void;
  onSave: (page: number, quote: string) => void;
  onRestore: () => void;
  onShowCandidate: (i: number) => void;
}) {
  const status = citationStatus(kpi);
  const pageLabel = (n: number) => pages.find((p) => p.number === n)?.label ?? `Page ${n}`;

  if (draft) {
    return (
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (draft.quote.trim()) onSave(draft.page, draft.quote);
        }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-medium text-ink">Edit citation</span>
          <label className="flex items-center gap-1.5">
            <span>Page</span>
            <select
              id="citation-page"
              value={draft.page}
              onChange={(e) => onDraft({ ...draft, page: Number(e.target.value) })}
              className="rounded border border-line bg-surface px-1.5 py-1 text-xs text-ink"
            >
              {pages.map((p) => (
                <option key={p.number} value={p.number}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <textarea
          id="citation-quote"
          autoFocus
          rows={3}
          value={draft.quote}
          onChange={(e) => onDraft({ ...draft, quote: e.target.value })}
          onKeyDown={(e) => {
            if (e.key === "Escape") onDraft(null);
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
              e.preventDefault();
              if (draft.quote.trim()) onSave(draft.page, draft.quote);
            }
          }}
          className="w-full resize-y rounded border border-line bg-surface px-2 py-1.5 font-mono text-xs text-ink"
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span>Tip: select text on the page to fill this in. The text must appear on the chosen page.</span>
          <div className="flex gap-1">
            <Button type="button" variant="ghost" onClick={() => onDraft(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" disabled={busy || !draft.quote.trim()}>
              {busy ? "Saving…" : "Save citation"}
            </Button>
          </div>
        </div>
        {error && <div className="text-red-700">{error}</div>}
      </form>
    );
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-ink">Cited · {pageLabel(kpi.source_page)}</span>
          <span className={`rounded px-1.5 py-0.5 text-[11px] ${status.tone}`}>{status.label}</span>
        </div>
        <div className="flex gap-1">
          {kpi.citation_edited_at && (
            <Button variant="ghost" onClick={onRestore} disabled={busy} className="px-2 py-1 text-xs">
              Restore model&apos;s citation
            </Button>
          )}
          <Button
            onClick={() => onDraft({ kpiId: kpi.id, page: kpi.source_page, quote: kpi.source_quote })}
            className="px-2 py-1 text-xs"
            title="c"
          >
            Edit citation
          </Button>
        </div>
      </div>
      <div className="break-words">“{kpi.source_quote}”</div>
      {kpi.citation_edited_at && kpi.extracted_source_quote && (
        <div className="break-words">
          Model cited {pageLabel(kpi.extracted_source_page ?? kpi.source_page)}: “
          {kpi.extracted_source_quote}”
        </div>
      )}
      {error && <div className="text-red-700">{error}</div>}
      {candidates && (
        <div>
          <div className="mb-1 font-medium text-ink">
            {candidates.length
              ? "Related text in this document (highlighted in blue)"
              : "No related text found. Select the right text on the page to cite it."}
          </div>
          <ul className="space-y-1">
            {candidates.map((c, i) => (
              <li
                key={`${c.page}:${c.start}`}
                className={`flex items-start gap-2 rounded px-1.5 py-1 ${
                  i === activeCandidate ? "bg-sky-100" : "hover:bg-sky-50"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onShowCandidate(i)}
                  className="min-w-0 flex-1 text-left"
                  title="Show on page"
                >
                  <span className="mr-1.5 text-muted">{c.label}</span>
                  <span className="break-words font-mono text-ink">{c.text}</span>
                  {c.has_value && (
                    <span className="ml-1.5 whitespace-nowrap text-emerald-700">· contains the value</span>
                  )}
                </button>
                <Button
                  onClick={() => onSave(c.page, c.text)}
                  disabled={busy}
                  className="px-2 py-0.5 text-xs"
                >
                  Use
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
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
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <span className="font-medium">{METRIC_LABELS[kpi.metric] ?? kpi.metric}</span>
            {kpi.citation_verified ? (
              <span title="Quote found on the cited page and contains the number" className="whitespace-nowrap text-xs text-emerald-700">
                ✓ cited
              </span>
            ) : (
              <span className="whitespace-nowrap text-xs text-amber-700">⚠ unverified</span>
            )}
            {kpi.citation_edited_at && (
              <span title="Citation set by a reviewer" className="whitespace-nowrap text-xs text-sky-700">
                ✎ citation edited
              </span>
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
  const [notice, setNotice] = useState<string | null>(null);
  const [draft, setDraft] = useState<CitationDraft | null>(null);
  const [citationBusy, setCitationBusy] = useState(false);
  const [citationError, setCitationError] = useState<{ kpi: number; message: string } | null>(null);
  const [activeCandidate, setActiveCandidate] = useState<{ kpi: number; index: number } | null>(null);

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
  const openDraft = draft && draft.kpiId === selectedId ? draft : null;
  const panelError = citationError && citationError.kpi === selectedId ? citationError.message : null;

  // Related lines, fetched only for values whose citation didn't check out.
  const needsCandidates = !!selected && !selected.citation_verified;
  const candidates = useData(
    () =>
      needsCandidates && selectedId
        ? api.citationCandidates(selectedId).then((items) => ({ kpi: selectedId, items }))
        : Promise.resolve(null),
    [selectedId, needsCandidates, selected?.source_quote],
  );
  const candidateItems =
    needsCandidates && candidates.data && candidates.data.kpi === selectedId ? candidates.data.items : null;
  const activeIdx = activeCandidate && activeCandidate.kpi === selectedId ? activeCandidate.index : null;

  const highlights = useMemo<Highlight[]>(() => {
    const out: Highlight[] = [];
    if (selected?.quote_span && selected.source_page === pageNum) {
      out.push({ start: selected.quote_span[0], end: selected.quote_span[1], kind: "quote" });
    }
    candidateItems?.forEach((c, i) => {
      if (c.page === pageNum) out.push({ start: c.start, end: c.end, kind: "candidate", active: i === activeIdx });
    });
    return out;
  }, [selected, pageNum, candidateItems, activeIdx]);

  const setKpis = kpis.setData;
  const replaceKpi = useCallback(
    (updated: KPI) => setKpis((prev) => prev?.map((k) => (k.id === updated.id ? updated : k))),
    [setKpis],
  );

  const act = useCallback(
    async (kpi: KPI, action: "approve" | "reject" | "reset" | "edit", value?: number) => {
      try {
        const updated = await api.review(kpi.id, { action, value });
        replaceKpi(updated);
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
    [replaceKpi, doc, ordered],
  );

  async function saveCitation(page: number, quote: string) {
    if (!selected) return;
    const kpiId = selected.id;
    setCitationBusy(true);
    try {
      replaceKpi(await api.updateCitation(kpiId, { source_page: page, source_quote: quote }));
      setDraft(null);
      setCitationError(null);
      setActiveCandidate(null);
      setManualPage(null); // show the page the new citation is on
      doc.reload();
    } catch (e) {
      setCitationError({ kpi: kpiId, message: e instanceof Error ? e.message : String(e) });
    } finally {
      setCitationBusy(false);
    }
  }

  async function restoreCitation() {
    if (!selected) return;
    const kpiId = selected.id;
    setCitationBusy(true);
    try {
      replaceKpi(await api.restoreCitation(kpiId));
      setCitationError(null);
      setManualPage(null);
      doc.reload();
    } catch (e) {
      setCitationError({ kpi: kpiId, message: e instanceof Error ? e.message : String(e) });
    } finally {
      setCitationBusy(false);
    }
  }

  // Keyboard: j/k move, a approve, r reject, e edit, u undo.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (editingId || openDraft || (e.target as HTMLElement).closest("input,textarea,select")) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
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
      else if (selected && e.key === "c") {
        e.preventDefault();
        setDraft({ kpiId: selected.id, page: selected.source_page, quote: selected.source_quote });
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ordered, selectedId, selected, editingId, openDraft, act]);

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
        <div className="flex flex-wrap gap-2">
          <a href={`/api/documents/${id}/file`} target="_blank" rel="noreferrer">
            <Button>Open original</Button>
          </a>
          <Button
            title="Re-run the citation checks on the stored quotes (no LLM call)"
            disabled={d.status === "processing" || d.status === "queued"}
            onClick={async () => {
              try {
                const r = await api.recheckCitations(id);
                await kpis.reload();
                doc.reload();
                setError(null);
                setNotice(
                  `Re-checked ${r.checked} citations: ${r.verified} verified, ${r.changed} updated.`,
                );
              } catch (e) {
                setError(e instanceof Error ? e.message : String(e));
              }
            }}
          >
            Re-check citations
          </Button>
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
      {notice && !error && (
        <div className="mb-4 flex items-center justify-between gap-3 rounded-md border border-line bg-surface px-3 py-2 text-sm text-muted">
          {notice}
          <button onClick={() => setNotice(null)} className="text-xs hover:text-ink">
            Dismiss
          </button>
        </div>
      )}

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
                  highlights={highlights}
                  onSelectText={(text) => {
                    if (!selected) return;
                    setCitationError(null);
                    setDraft({ kpiId: selected.id, page: page.number, quote: text });
                  }}
                />
              ) : (
                <Spinner />
              )}
            </div>
            {selected && (
              <div className="max-h-[45%] overflow-auto border-t border-line bg-slate-50 px-4 py-3 text-xs text-muted">
                <CitationPanel
                  kpi={selected}
                  pages={pages.data ?? []}
                  draft={openDraft}
                  candidates={candidateItems}
                  activeCandidate={activeIdx}
                  busy={citationBusy}
                  error={panelError}
                  onDraft={(next) => {
                    setDraft(next);
                    setCitationError(null);
                    if (next && next.page !== pageNum) setPageNum(next.page);
                  }}
                  onSave={saveCitation}
                  onRestore={restoreCitation}
                  onShowCandidate={(i) => {
                    const c = candidateItems?.[i];
                    if (!c) return;
                    setActiveCandidate({ kpi: selected.id, index: i });
                    setPageNum(c.page);
                  }}
                />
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
                <kbd>e</kbd> edit · <kbd>u</kbd> undo · <kbd>c</kbd> citation · select page text to cite it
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
