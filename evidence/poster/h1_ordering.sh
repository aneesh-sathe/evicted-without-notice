#!/usr/bin/env bash
# H1's ordering read on dev data, with #123's `evn-analyze infer`, for the poster. No GPU.
# Three groups, one per dev A3 grid at its own Random: #121's SnapKV grid with its trusted-window
# grid, #24's ExpectedAttention grid and #25's Knorm grid. #24's committed grades predate the decode
# column, so its records are regraded here. Exploratory: the primary cell's exact test can't go
# below p = 0.25 on 9 templates, so no read here is a test.
set -uo pipefail
out="${1:-evidence/poster/run/h1-ordering}"
mkdir -p "$out"
h3=evidence/36/h3-dev-pilot/run
uv run --frozen evn-grade grade --scenarios evidence/24/run/eval-8k \
  --runs evidence/24/run/grid-expected-attention/records --out "$out/graded-24-ea" >"$out/grade-24-ea.txt" 2>&1 || exit 1
rm -rf "$out/graded-24-ea/records"
uv run --frozen evn-analyze infer --plan configs/analysis/confirmatory.json \
  --grades "$h3/graded-base/grades.csv" "$h3/graded-trusted-window/grades.csv" \
  --grades "$out/graded-24-ea/grades.csv" \
  --grades evidence/25/run/graded-knorm/grades.csv \
  --out "$out/infer" >"$out/infer.txt" 2>&1
code=$?
grep "H1 ordering" "$out/infer/hypotheses.csv"
exit $code
