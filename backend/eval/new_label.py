"""Start a hand label for a real report.

    python -m eval.new_label path/to/report.pdf --company "Acme" --data eval/data/private

Copies the report into <data>/docs/ and writes <data>/labels/<file>.json with an empty
`kpis` list and "verified": false, plus a .txt dump of the parsed pages to label from.
Fill in kpis by reading the report yourself (do not copy the model's output: that
anchors the label to the model and inflates accuracy), then set "verified": true.
eval.run ignores labels that are not verified.

Label entry format:
    {"metric": "revenue", "period_end": "2025-09-30", "value": 12450000}
Values are normalized: full currency units (12450000, not 12,450 in $000s), percentages
in points (34.5), counts as integers. The metric names are those in app/kpis.py.
"""

import argparse
import json
import shutil
from pathlib import Path

from app.kpis import METRICS
from app.parsing import detect_content_type, parse_document


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--company", required=True)
    ap.add_argument("--data", default="eval/data/private", type=Path)
    args = ap.parse_args()

    (args.data / "docs").mkdir(parents=True, exist_ok=True)
    (args.data / "labels").mkdir(parents=True, exist_ok=True)
    for f in args.files:
        data = f.read_bytes()
        pages = parse_document(data, detect_content_type(f.name, data))
        dest = args.data / "docs" / f.name
        shutil.copyfile(f, dest)
        (args.data / "docs" / f"{f.name}.txt").write_text(
            "\n\n".join(f"===== {p.label} =====\n{p.text}" for p in pages))
        label_path = args.data / "labels" / f"{f.name}.json"
        if label_path.exists():
            print(f"skip {label_path} (exists)")
            continue
        label_path.write_text(json.dumps({
            "document": f.name, "company": args.company, "layout": "real",
            "source": "hand-labeled", "verified": False,
            "metrics_reference": {m.value: d.definition for m, d in METRICS.items()},
            "kpis": [],
        }, indent=2))
        print(f"wrote {label_path} ({len(pages)} pages)")


if __name__ == "__main__":
    main()
