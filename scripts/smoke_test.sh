#!/usr/bin/env bash
# End-to-end smoke test against a running stack:
# create company -> upload PDF -> wait for the worker -> review -> dashboard.
#   ./scripts/smoke_test.sh http://localhost:3000
set -euo pipefail

BASE="${1:-http://localhost:3000}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DOC="$(ls "$ROOT"/backend/eval/data/synthetic/docs/*board_pack.pdf | head -1)"
json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

echo "web: $(curl -sf -o /dev/null -w '%{http_code}' "$BASE/")"

NAME="Smoke Test Co $(date +%s)"
CID=$(curl -sf -X POST "$BASE/api/companies" -H 'Content-Type: application/json' \
  -d "{\"name\": \"$NAME\", \"sector\": \"Test\"}" | json 'd["id"]')
echo "company $CID"

# Retry briefly: the S3 container may still be starting when the stack reports ready.
DID=""
for _ in $(seq 15); do
  DID=$(curl -sf -X POST "$BASE/api/documents" -F "company_id=$CID" -F "file=@$DOC" \
    | json 'd["id"]' 2>/dev/null) && break
  sleep 2
done
[[ -n "$DID" ]] || { echo "upload failed"; exit 1; }
echo "document $DID uploaded; waiting for worker"

for _ in $(seq 60); do
  STATUS=$(curl -sf "$BASE/api/documents/$DID" | json 'd["status"]')
  [[ "$STATUS" == "needs_review" || "$STATUS" == "failed" ]] && break
  sleep 1
done
echo "status: $STATUS"
[[ "$STATUS" == "needs_review" ]] || { curl -s "$BASE/api/documents/$DID"; exit 1; }

N=$(curl -sf "$BASE/api/documents/$DID/kpis" | json 'len(d)')
echo "kpis extracted: $N"
[[ "$N" -gt 0 ]]

APPROVED=$(curl -sf -X POST "$BASE/api/documents/$DID/approve-verified" | json 'd["approved"]')
echo "approved: $APPROVED"

REV=$(curl -sf "$BASE/api/dashboard" | json \
  "next(r for r in d['rows'] if r['company_id']==$CID)['latest'].get('revenue',{}).get('value')")
echo "dashboard revenue: $REV"
[[ "$REV" != "None" ]]
echo "smoke test passed"
