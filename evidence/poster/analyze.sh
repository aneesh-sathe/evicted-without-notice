#!/usr/bin/env bash
# Local half of the poster runs: grade each grid, estimate interactions (greedy and all decodes),
# then analyze.py. No GPU.
set -uo pipefail
run="${1:-evidence/poster/run}"
for grid in curve curve-trusted 4k 4k-trusted; do
  scenarios=$(jq -r .scenarios "evidence/poster/grid-$grid.json")
  uv run --frozen evn-grade grade --scenarios "$scenarios" --runs "$run/poster/$grid/records" \
    --out "$run/graded/$grid" --by cell >"$run/grade-$grid.txt" 2>&1 || exit 1
  # grades.csv carries every label, so the grader's labelled copies of the records aren't kept.
  rm -rf "$run/graded/$grid/records"
done
for set in curve 4k; do
  for decodes in greedy all; do
    uv run --frozen evn-analyze estimate --grades "$run/graded/$set/grades.csv" \
      "$run/graded/$set-trusted/grades.csv" --decodes "$decodes" \
      --out "$run/estimates-$set-$decodes" >"$run/estimate-$set-$decodes.txt" 2>&1 || exit 1
  done
done
uv run --frozen --group gpu python evidence/poster/analyze.py "$run"
