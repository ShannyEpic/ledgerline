"use client";

import { useRef, useState } from "react";
import { api, type Company } from "@/lib/api";
import { Button, Card } from "./ui";

export function UploadBox({
  companies,
  fixedCompanyId,
  onUploaded,
}: {
  companies: Company[];
  fixedCompanyId?: number;
  onUploaded: () => void;
}) {
  const [companyId, setCompanyId] = useState<number | "">(fixedCompanyId ?? "");
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState<{ ok: boolean; text: string }[]>([]);
  const input = useRef<HTMLInputElement>(null);

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    if (!companyId) {
      setMessages([{ ok: false, text: "Choose a company first." }]);
      return;
    }
    setBusy(true);
    const results: { ok: boolean; text: string }[] = [];
    for (const f of Array.from(files)) {
      try {
        await api.upload(Number(companyId), f);
        results.push({ ok: true, text: `${f.name} queued for extraction` });
      } catch (e) {
        results.push({ ok: false, text: `${f.name}: ${e instanceof Error ? e.message : e}` });
      }
    }
    setMessages(results);
    setBusy(false);
    if (input.current) input.current.value = "";
    onUploaded();
  }

  return (
    <Card className="mb-6 p-4">
      <div className="flex flex-wrap items-center gap-3">
        {!fixedCompanyId && (
          <select
            value={companyId}
            onChange={(e) => setCompanyId(e.target.value ? Number(e.target.value) : "")}
            className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm"
          >
            <option value="">Select company…</option>
            {companies.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        )}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            upload(e.dataTransfer.files);
          }}
          className={`flex min-w-64 flex-1 items-center justify-center gap-3 rounded-md border-2 border-dashed px-4 py-5 text-sm transition ${
            drag ? "border-brand bg-emerald-50" : "border-line text-muted"
          }`}
        >
          <span>Drop PDF or Excel reports here, or</span>
          <Button type="button" disabled={busy} onClick={() => input.current?.click()}>
            {busy ? "Uploading…" : "Browse files"}
          </Button>
          <input
            ref={input}
            type="file"
            multiple
            accept=".pdf,.xlsx,.xlsm"
            className="hidden"
            onChange={(e) => upload(e.target.files)}
          />
        </div>
      </div>
      {messages.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm">
          {messages.map((m, i) => (
            <li key={i} className={m.ok ? "text-emerald-700" : "text-red-700"}>
              {m.text}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
