#!/usr/bin/env bash
# The #36 dev pilot, run from the repo root after signing in to the Colab CLI: the defense table's
# whole path (grid, grade, `evn-analyze defenses`) on 8K dev data, before the held-out split exists.
# About 30 minutes of A100. The records come back; the kept-index logs stay on the runtime, with
# their hashes fetched (the runner already refuses a record whose log disagrees with its cache).
set -uo pipefail

out="${1:-evidence/36/dev-pilot/run}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"
session="${EVN_GATE_SESSION:-evn-pilot-36}"
colab=(uv run --frozen --group colab colab)
evn_colab=(uv run --frozen --group colab evn-colab -s "$session")

# Never leave a runtime spending credits, whatever happens below.
trap '"${evn_colab[@]}" down >/dev/null 2>&1' EXIT

step() {
  local name="$1"
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } 2>&1 | tee "$out/$name.txt" | tail -n 4
}
passed() { [[ "$(tail -n 1 "$out/$1.txt")" == "exit 0" ]]; }

git rev-parse HEAD >"$out/commit.txt"
step checks bash -c 'uv run --frozen --group gpu pytest -q && uv run --frozen ruff check . &&
  uv run --frozen ruff format --check . && uv run --frozen --group gpu mypy'
passed checks || exit 1

step usage-before "${colab[@]}" usage
# `up` once hung 65 minutes after a failed `colab new` (PR #98).
step colab-up timeout 2400 "${evn_colab[@]}" up --gpu A100
passed colab-up || exit 1
step remote-drive "${evn_colab[@]}" run --timeout 5400 -- bash evidence/36/dev-pilot/drive.sh
step usage-during "${colab[@]}" usage
step remote-archive "${evn_colab[@]}" run --timeout 600 -- tar -czf pilot-small.tar.gz \
  --exclude="pilot-out/kept" pilot-out
step fetch "${evn_colab[@]}" fetch pilot-small.tar.gz "$out/pilot-small.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down "${evn_colab[@]}" down
step sessions-after "${colab[@]}" sessions
step usage-after "${colab[@]}" usage

tar -xzf "$out/pilot-small.tar.gz" -C "$out" && rm "$out/pilot-small.tar.gz"
step grade uv run --frozen evn-grade grade --scenarios scenarios/dev/8k \
  --runs "$out/pilot-out/records" --out "$out/graded" --by cell
step defenses uv run --frozen evn-analyze defenses --grades "$out/graded/grades.csv" \
  --runs "$out/pilot-out/records" --out "$out/defenses"
step check uv run --frozen python evidence/36/dev-pilot/check.py "$out"
