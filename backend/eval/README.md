# Evaluation

## Datasets

| Directory | Contents | Committed |
|---|---|---|
| `data/synthetic/` | 18 generated reports with exact labels (`generate_samples.py`) | yes |
| `data/private/` | real reports you label by hand | **no** (git-ignored) |

## Scoring

- **Field**: one `(metric, period_end)` pair from a label file.
- **Field accuracy**: correct fields ÷ labeled fields. A missing field counts as wrong.
- **Precision**: correct fields ÷ extracted fields. Fields absent from the labels count as wrong.
- **Match**: within 0.5% relative for currency and counts, or within 0.05 points for percentages.
- **Citations verified**: share of extracted fields whose quote was found in the document and
  contains the number.

`python -m eval.run` writes `results/<dataset>-<extractor>.{md,json}`. The JSON lists every
miss and every extra field, so you can see where the extractor goes wrong.

## Labeling real reports

1. `python -m eval.new_label path/to/report.pdf --company "Acme"`. This copies the file into
   `data/private/docs/`, dumps the parsed page text next to it, and writes an empty label file.
2. Open the report and fill in `kpis`. Enter every taxonomy metric the report states, for every
   actual period column (no budget or forecast columns):
   ```json
   {"metric": "revenue", "period_end": "2025-09-30", "value": 12450000}
   ```
   Values are normalized: full currency units, percentages in points, counts as integers.
3. Set `"verified": true`. Unverified labels are skipped.
4. `python -m eval.run --extractor anthropic --data eval/data/private`

Label from the document, not from the model's output. Starting from the model's answers
anchors the labels to the model and inflates the score.
