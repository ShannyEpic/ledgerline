"""Field-level accuracy eval.

    python -m eval.run --data eval/data/synthetic --extractor heuristic
    python -m eval.run --data eval/data/synthetic --extractor gemini
    python -m eval.run --data eval/data/private   --extractor gemini

A "field" is one (metric, period_end) pair in a label file. Scoring:

  * field accuracy = labeled fields extracted with the correct value / all labeled fields
                     (a missing field counts as wrong)
  * precision      = correct extracted fields / all extracted fields
                     (extra fields that are not in the labels count against precision)
  * citation rate  = extracted fields whose quote was found on a page of the document

Values match when they agree within 0.5% relative (currency/count) or 0.05 points
(percentages). Only label files with "verified": true are scored.
"""

import argparse
import asyncio
import json
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from app.config import get_settings
from app.extraction.postprocess import NormalizedKPI, normalize
from app.extraction.providers import TransientExtractionError, get_extractor
from app.kpis import METRICS, Metric, Unit
from app.parsing import detect_content_type, parse_document

MAX_TRIES = 5


async def extract_with_retry(extractor, pages, filename):
    """Same backoff as the worker: free-tier APIs return 429/503 under load."""
    for attempt in range(1, MAX_TRIES + 1):
        try:
            return await extractor.extract(pages, filename)
        except TransientExtractionError:
            if attempt == MAX_TRIES:
                raise
            await asyncio.sleep(min(60, 5 * 2**attempt))


@dataclass
class DocResult:
    document: str
    layout: str
    labeled: int
    extracted: int
    correct: int
    citation_verified: int
    seconds: float
    error: str | None = None
    misses: list[dict] = field(default_factory=list)
    extras: list[dict] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    per_metric: dict = field(default_factory=dict)  # metric -> [correct, labeled]


def per_metric(labels: list[dict], misses: list[dict]) -> dict:
    out: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for lbl in labels:
        out[lbl["metric"]][1] += 1
        out[lbl["metric"]][0] += 1
    for m in misses:
        out[m["metric"]][0] -= 1
    return dict(out)


def values_match(metric: str, truth: float, pred: float) -> bool:
    if METRICS[Metric(metric)].unit == Unit.PERCENT:
        return abs(truth - pred) <= 0.05
    if truth == 0:
        return abs(pred) < 1e-9
    return abs(truth - pred) / abs(truth) <= 0.005


def score(labels: list[dict], preds: list[NormalizedKPI]) -> tuple[int, list[dict], list[dict]]:
    truth = {(lbl["metric"], lbl["period_end"]): float(lbl["value"]) for lbl in labels}
    pred = {(p.metric, p.period_end.isoformat()): p.value for p in preds}
    correct, misses, extras = 0, [], []
    for key, t in truth.items():
        if key in pred and values_match(key[0], t, pred[key]):
            correct += 1
        else:
            misses.append({"metric": key[0], "period_end": key[1], "expected": t,
                           "got": pred.get(key)})
    for key, v in pred.items():
        if key not in truth:
            extras.append({"metric": key[0], "period_end": key[1], "got": v})
    return correct, misses, extras


async def eval_doc(extractor, doc_path: Path, label: dict, sem: asyncio.Semaphore) -> DocResult:
    async with sem:
        t0 = time.perf_counter()
        data = doc_path.read_bytes()
        try:
            pages = parse_document(data, detect_content_type(doc_path.name, data))
            out = await extract_with_retry(extractor, pages, doc_path.name)
            preds = normalize(out.result.kpis, pages)
        except Exception as e:  # noqa: BLE001 - an eval should report, not crash
            return DocResult(doc_path.name, label.get("layout", "?"), len(label["kpis"]), 0, 0,
                             0, time.perf_counter() - t0, error=f"{type(e).__name__}: {e}",
                             misses=label["kpis"],
                             per_metric=per_metric(label["kpis"], label["kpis"]))
        correct, misses, extras = score(label["kpis"], preds)
        return DocResult(
            document=doc_path.name, layout=label.get("layout", "?"),
            labeled=len(label["kpis"]), extracted=len(preds), correct=correct,
            citation_verified=sum(p.citation_verified for p in preds),
            seconds=time.perf_counter() - t0, misses=misses, extras=extras,
            input_tokens=out.input_tokens or 0, output_tokens=out.output_tokens or 0,
            per_metric=per_metric(label["kpis"], misses),
        )


def summarize(results: list[DocResult]) -> dict:
    labeled = sum(r.labeled for r in results)
    extracted = sum(r.extracted for r in results)
    correct = sum(r.correct for r in results)
    by_metric: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in results:
        for metric, (c, n) in r.per_metric.items():
            by_metric[metric][0] += c
            by_metric[metric][1] += n
    by_layout: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in results:
        by_layout[r.layout][0] += r.correct
        by_layout[r.layout][1] += r.labeled
    return {
        "documents": len(results),
        "errors": sum(1 for r in results if r.error),
        "labeled_fields": labeled,
        "extracted_fields": extracted,
        "correct_fields": correct,
        "field_accuracy": correct / labeled if labeled else None,
        "precision": correct / extracted if extracted else None,
        "citation_verified_rate": (sum(r.citation_verified for r in results) / extracted
                                   if extracted else None),
        "by_layout": {k: {"correct": c, "labeled": n, "accuracy": c / n if n else None}
                      for k, (c, n) in sorted(by_layout.items())},
        "by_metric": {k: {"correct": c, "labeled": n, "accuracy": c / n if n else None}
                      for k, (c, n) in sorted(by_metric.items())},
        "input_tokens": sum(r.input_tokens for r in results),
        "output_tokens": sum(r.output_tokens for r in results),
    }


def render_markdown(meta: dict, summary: dict, results: list[DocResult]) -> str:
    pct = lambda x: "n/a" if x is None else f"{100 * x:.1f}%"  # noqa: E731
    lines = [
        f"# Eval: {meta['extractor']} on `{meta['data']}`",
        "",
        f"Run at {meta['run_at']} - model `{meta.get('model') or '-'}` - prompt "
        f"`{meta['prompt_version']}`",
        "",
        "| Metric | Value |", "|---|---|",
        f"| Documents | {summary['documents']} ({summary['errors']} errors) |",
        f"| Labeled fields | {summary['labeled_fields']} |",
        f"| **Field-level accuracy** | **{pct(summary['field_accuracy'])}** "
        f"({summary['correct_fields']}/{summary['labeled_fields']}) |",
        f"| Precision | {pct(summary['precision'])} |",
        f"| Citations verified | {pct(summary['citation_verified_rate'])} |",
        "", "## By layout", "", "| Layout | Accuracy |", "|---|---|",
    ]
    for k, v in summary["by_layout"].items():
        lines.append(f"| {k} | {pct(v['accuracy'])} ({v['correct']}/{v['labeled']}) |")
    lines += ["", "## By metric", "", "| Metric | Accuracy |", "|---|---|"]
    for k, v in summary["by_metric"].items():
        lines.append(f"| {k} | {pct(v['accuracy'])} ({v['correct']}/{v['labeled']}) |")
    lines += ["", "## Per document", "", "| Document | Correct | Extracted | Error |",
              "|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r.document} | {r.correct}/{r.labeled} | {r.extracted} | "
                     f"{r.error or ''} |")
    return "\n".join(lines) + "\n"


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--data", default="eval/data/synthetic",
                    help="directory containing docs/ and labels/")
    ap.add_argument("--extractor", choices=["gemini", "anthropic", "heuristic"], default=None)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--out", default="eval/results")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    from app.extraction.prompt import PROMPT_VERSION

    settings = get_settings()
    extractor = get_extractor(settings, args.extractor)
    data = Path(args.data)
    label_files = sorted((data / "labels").glob("*.json"))
    jobs, skipped = [], 0
    for lf in label_files:
        label = json.loads(lf.read_text())
        if not label.get("verified"):
            skipped += 1
            continue
        jobs.append((data / "docs" / label["document"], label))
    if args.limit:
        jobs = jobs[: args.limit]
    if not jobs:
        raise SystemExit(f"no verified label files under {data / 'labels'}")

    sem = asyncio.Semaphore(args.concurrency)
    results = await asyncio.gather(*(eval_doc(extractor, p, lbl, sem) for p, lbl in jobs))
    summary = summarize(results)
    meta = {
        "extractor": extractor.name,
        "model": {"anthropic": settings.llm_model,
                  "gemini": settings.gemini_model}.get(extractor.name),
        "prompt_version": PROMPT_VERSION,
        "data": str(data),
        "run_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "skipped_unverified_labels": skipped,
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{data.name}-{extractor.name}"
    (out / f"{stem}.json").write_text(json.dumps(
        {"meta": meta, "summary": summary, "documents": [r.__dict__ for r in results]},
        indent=2, default=str))
    (out / f"{stem}.md").write_text(render_markdown(meta, summary, results))
    print(render_markdown(meta, summary, results))
    if skipped:
        print(f"(skipped {skipped} label files not marked verified)")


if __name__ == "__main__":
    asyncio.run(main())
