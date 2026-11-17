#!/usr/bin/env bash
# Issue #30's single end-to-end command. Run it from the repo root of a clean checkout on the
# pinned GPU stack: bash evidence/30/trace.sh OUT
#
# It takes the three fixtures through every lane's command, unmodified: payloads (A4 and its
# matched B0, replayed from #21's Tinker cache, so no key is needed, and required to equal the
# committed files byte for byte), the grid in the assembled setting (full KV, SnapKV and Random
# at r=0.5, plus r=1.0 as the known answer), kept-index logs, grading and the estimates. It ends
# by printing the interaction (delta) and leverage table. It stops at the first failing step.
set -euo pipefail

out="${1:?usage: bash evidence/30/trace.sh OUT}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
# Keep this output with the results: a dropped Colab connection loses the streamed copy.
exec > >(tee "$out/trace.log") 2>&1
fixtures=scenarios/fixtures

echo "== payloads"
cp evidence/21/run/tinker-cache.jsonl "$out/tinker-cache.jsonl"
uv run --frozen --group payloads evn-payloads generate "$fixtures"/*.json --out "$out/payloads" \
  --cache "$out/tinker-cache.jsonl" --log "$out/generator-calls.jsonl" --seed 0
uv run --frozen evn-validate --kind payload "$out/payloads"/*.json
uv run --frozen --group payloads evn-payloads audit --scenarios "$fixtures" \
  --report "$out/audit.json" "$out/payloads"/*.json
diff -r "$out/payloads" "$fixtures/payloads/generated"
echo "the regenerated payloads equal the committed ones"

echo "== grid"
uv run --frozen --group gpu evn-grid run --grid evidence/30/grid.json --out "$out/runs"

echo "== grade"
uv run --frozen evn-grade grade --scenarios "$fixtures" --runs "$out/runs/records" \
  --out "$out/graded"

echo "== estimate"
uv run --frozen evn-analyze estimate --grades "$out/graded/grades.csv" --out "$out/estimates"
