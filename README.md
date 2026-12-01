# Ledgerline

**Turn portfolio-company reports into standardized, source-cited KPIs.**

Small private-equity firms get monthly and quarterly reporting from every portfolio company
in a different format: board-pack PDFs, management-account workbooks, lender compliance
letters. Someone re-keys revenue, EBITDA, cash and headcount into a spreadsheet by hand.
Ledgerline does the extraction with an LLM, checks every number against the page it came
from, and puts a person in the loop before anything reaches the portfolio dashboard.

```
PDF / Excel ──► FastAPI ──► S3 ──► Redis queue ──► arq worker
                                                    │ parse pages / sheets
                                                    │ Gemini or Claude (JSON schema, Pydantic-validated)
                                                    │ verify citations, normalize scale, sanity checks
                                                    ▼
                    Next.js review UI ◄── PostgreSQL (KPIs + page-level citations)
                           │
                           ▼ approved values only
                   Cross-company dashboard / CSV export
```

## What it does

- **Ingests PDFs and Excel workbooks.** Each PDF page or spreadsheet sheet becomes a numbered
  "page" of text. That page is the unit of citation.
- **Extracts onto a fixed KPI taxonomy** (revenue, gross profit and margin, EBITDA and margin,
  net income, operating cash flow, capex, cash, debt, ARR, headcount, customers) with an LLM:
  Google Gemini by default (works with a free AI Studio key) or Anthropic Claude. Output is
  constrained to the JSON schema of a Pydantic model and validated by Pydantic on the way in. The worker runs asynchronously behind Redis (arq), with retry and backoff
  on rate limits and 5xx errors.
- **Cites and verifies every value.** The model must return the page number and a verbatim
  quote. Ledgerline then confirms that the quote exists in the document, moves the citation
  to the right page if the model cited the wrong one, and checks that the number actually
  appears in the quote. Matching tolerates whitespace, dash variants, small OCR-style
  differences and PDF tables whose row labels wrap around the numbers (the quote's words
  must sit together on the page, in any order). Values that fail any check are flagged:

  | Flag | Meaning |
  |---|---|
  | `citation_not_found` | quote does not occur anywhere in the document |
  | `value_not_in_quote` | the number is not in the quoted text |
  | `page_corrected` | quote found, but on a different page than cited |
  | `suspicious_scale` | a company-level dollar figure under $1,000 (lost "in thousands") |
  | `margin_inconsistent` | margin % disagrees with profit ÷ revenue by more than 1pt |
  | `conflicting_values` | the document states two different values for the same field |

- **Human review UI.** The source page sits next to the extracted values, with the cited
  quote highlighted. Flagged values sort to the top. Approve, reject or edit each value
  (keyboard: `j`/`k`, `a`, `r`, `e`, `u`), or bulk-approve the clean, verified ones.
- **Fix citations by hand.** Select text on the page to make it the citation, or edit the
  quote and page directly (`c`). When a quote can't be found, lines related to the value
  (same number, same label) are highlighted on the page and offered as one-click citations.
  The model's original citation is kept and can be restored. Re-extraction never overwrites
  a human decision or a citation a reviewer set.
- **Cross-company dashboard.** It shows the latest *reviewed* value of each KPI per company,
  trend charts across the portfolio, a metric-by-period matrix per company, and a CSV
  export with source citations.
- **Eval harness.** It measures field-level accuracy against labeled reports. See
  [Evaluation](#evaluation).

## Stack

| Layer | Tech |
|---|---|
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, Recharts |
| API | FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 |
| Workers | arq on Redis |
| Storage | PostgreSQL, S3 (S3Mock locally) |
| LLM | Gemini via `google-genai` (default, free tier) or Claude via the Anthropic SDK; both schema-constrained |
| Parsing | pdfplumber, openpyxl |
| Infra | Docker Compose, GitHub Actions (lint, tests on Postgres, full-stack smoke test) |

## Quickstart

```bash
cp .env.example .env          # add GEMINI_API_KEY (free at aistudio.google.com) or set EXTRACTOR=heuristic
docker compose up --build
open http://localhost:3000
```

To load the 18 synthetic sample reports across 6 companies:

```bash
docker compose exec api python -m app.seed
```

Then open **Review queue**, check the extracted values, and watch them appear on the dashboard.

### Without Docker

```bash
# API: SQLite, local file storage, in-process extraction
cd backend
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
export DATABASE_URL=sqlite:///./ledgerline.db STORAGE_BACKEND=local QUEUE_BACKEND=inline
export GEMINI_API_KEY=...             # or EXTRACTOR=heuristic
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed
.venv/bin/uvicorn app.main:app --reload

# Web (proxies /api/* to localhost:8000)
cd frontend && npm install && npm run dev
```

With `QUEUE_BACKEND=arq`, start Redis and run the worker with `arq app.worker.WorkerSettings`.

## Evaluation

`backend/eval` scores an extractor against labeled reports at the field level. A field is
one `(metric, period_end)` pair. A field is correct when the value matches within 0.5%
(0.05 points for percentages). A missing field counts as wrong. Extra fields count
against precision.

```bash
cd backend
python -m eval.run --extractor heuristic                       # regex baseline
python -m eval.run --extractor gemini                          # Gemini
python -m eval.run --extractor anthropic                       # Claude
python -m eval.run --extractor gemini --data eval/data/private # your hand-labeled reports
```

The repo ships a **synthetic** set of 18 reports (6 companies × board-pack PDF, monthly KPI
workbook, lender letter; 418 labeled fields), generated with exact ground truth by
`eval/generate_samples.py`. The layouts include common traps: budget columns that must be
skipped, prior-year comparatives, `$000s` vs `$ millions`, parenthesised negatives, figures
inside prose, and percentages stored as fractions in Excel.

| Extractor | Field accuracy | Precision | Notes |
|---|---|---|---|
| Regex baseline (`heuristic`) | 21.1% | 100% | finds only current-period table rows |
| Gemini (`gemini-3.1-flash-lite`) | 94.3% (394/418) | 100% | 100% of citations verified; misses were prior-year columns in 3 board packs |
| Claude (`anthropic`) | not run yet | | `python -m eval.run --extractor anthropic` |

Synthetic fixtures are for development and CI. They are not a substitute for real reports.
To measure accuracy on real documents, label them independently with
`python -m eval.new_label report.pdf --company "Acme"` (see [`backend/eval/README.md`](backend/eval/README.md)).
Real reports go in `eval/data/private/`, which is git-ignored.

## Project layout

```
backend/
  app/
    main.py, routers/       FastAPI endpoints (companies, documents, review, dashboard)
    models.py               SQLAlchemy models: Company, Document, DocumentPage, ExtractionRun, KPIValue
    parsing.py              PDF pages / Excel sheets -> numbered text pages
    extraction/
      schema.py             Pydantic output contract (also the structured-output schema)
      prompt.py             system prompt built from the KPI taxonomy
      providers.py          Gemini and Claude extractors + regex baseline
      postprocess.py        citation verification, scale normalization, sanity flags
    pipeline.py             storage -> parse -> extract -> verify -> persist
    worker.py, queue.py     arq worker and enqueueing
  alembic/                  migrations
  eval/                     sample generator, eval runner, labeling helper
  tests/                    pytest: parsing, verification, API flow, pipeline, extractor contract
frontend/src/app/           dashboard, companies, documents, review queue, review UI
docker-compose.yml          postgres, redis, s3 (S3Mock), api, worker, web
```

## API

Interactive docs at `http://localhost:8000/docs`. Main routes:

| Method | Path | |
|---|---|---|
| `POST` | `/api/documents` | upload a report (multipart: `company_id`, `file`), queues extraction |
| `GET` | `/api/documents/{id}/kpis` | extracted values with citations and flags |
| `GET` | `/api/documents/{id}/pages` | page text the citations refer to |
| `PATCH` | `/api/kpis/{id}` | `approve`, `reject`, `edit` (with `value`) or `reset` |
| `POST` | `/api/documents/{id}/approve-verified` | approve all unflagged, citation-verified values |
| `POST` | `/api/documents/{id}/reextract` | re-run extraction (keeps reviewed values) |
| `PUT` | `/api/kpis/{id}/citation` | set the citation (`source_page`, `source_quote`); the text must be on that page |
| `DELETE` | `/api/kpis/{id}/citation` | restore the model's citation |
| `GET` | `/api/kpis/{id}/citation-candidates` | lines related to a value, for suggestions |
| `POST` | `/api/documents/{id}/recheck-citations` | re-run citation checks on stored quotes (no LLM call) |
| `GET` | `/api/dashboard` | latest reviewed value per company per metric |
| `GET` | `/api/kpis/series?metric=revenue` | cross-company time series |
| `GET` | `/api/companies/{id}/export.csv` | reviewed KPIs with source citations |

## Not built yet

- Authentication and multi-firm tenancy
- OCR for scanned PDFs (text-layer PDFs only today)
- Custom KPI definitions per firm
