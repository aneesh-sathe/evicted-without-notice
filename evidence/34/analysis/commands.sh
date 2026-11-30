#!/usr/bin/env bash
# #34's analysis code: the known answer against #32, the must-fails, and the held-out read driven
# end to end on three dev grids. No GPU and no model; about a minute on a laptop.
set -uo pipefail

out="${1:-evidence/34/analysis/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
dir=evidence/34/analysis
plan=configs/analysis/confirmatory.json
h3=evidence/36/h3-dev-pilot/run

step() {
  local name="$1"
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } 2>&1 | tee "$out/$name.txt" | tail -n 3
}

git rev-parse HEAD >"$out/commit.txt"
step checks bash -c 'uv run --frozen pytest -q && uv run --frozen ruff check . &&
  uv run --frozen ruff format --check . && uv run --frozen mypy'
step agreement uv run --frozen python "$dir/agreement.py"

# Three dev grids, one --grades group each, as the six held-out grids will be: #31's A1 grid,
# #121's A3-for-SnapKV grid with its trusted-window grid beside it, and #24's A3 grid for
# ExpectedAttention. #31's and #24's committed grades predate the decode column, so they are
# regraded here from their committed records.
step grade-31 uv run --frozen evn-grade grade --scenarios scenarios/dev/8k \
  --runs evidence/31/run/pilot-out/records --out "$out/graded-31"
step grade-24-ea uv run --frozen evn-grade grade --scenarios evidence/24/run/eval-8k \
  --runs evidence/24/run/grid-expected-attention/records --out "$out/graded-24-ea"
# The grader also writes a labelled copy of every record (26 MB for #31). grades.csv carries every
# label, and the copies come back by rerunning the step, so they are not kept.
rm -rf "$out/graded-31/records" "$out/graded-24-ea/records"
groups=(--grades "$out/graded-31/grades.csv"
  --grades "$h3/graded-base/grades.csv" "$h3/graded-trusted-window/grades.csv"
  --grades "$out/graded-24-ea/grades.csv")
step infer uv run --frozen evn-analyze infer --plan "$plan" "${groups[@]}" --out "$out/infer"
step infer-all uv run --frozen evn-analyze infer --plan "$plan" "${groups[@]}" --decodes all \
  --out "$out/infer-all"

# Each group's own estimates, which every tested point and every one-grid interval must equal.
step estimate-31 uv run --frozen evn-analyze estimate --grades "$out/graded-31/grades.csv" \
  --out "$out/estimates-31"
step estimate-121 uv run --frozen evn-analyze estimate --grades "$h3/graded-base/grades.csv" \
  "$h3/graded-trusted-window/grades.csv" --out "$out/estimates-121"
step estimate-24-ea uv run --frozen evn-analyze estimate \
  --grades "$out/graded-24-ea/grades.csv" --out "$out/estimates-24-ea"

# Must-fail: the same grid in two groups could carry one cell twice, so infer refuses it.
step must-fail uv run --frozen evn-analyze infer --plan "$plan" \
  --grades "$h3/graded-base/grades.csv" --grades "$h3/graded-base/grades.csv" \
  --out "$out/must-fail"

step check uv run --frozen python "$dir/check.py" "$out"
[[ "$(tail -n 1 "$out/check.txt")" == "exit 0" ]]
