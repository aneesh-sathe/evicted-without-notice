#!/usr/bin/env bash
# Gate for issue #103, run from the repo root. No GPU and no model: it grades #60's committed
# records, the only ones with sampled decodes, and estimates both outcomes from them.
set -uo pipefail

out="${1:-evidence/103/run}"
baseline="${BASELINE_COMMIT:-main}"
[[ -e "$out" ]] && { echo "$out exists; pass a new directory"; exit 1; }
mkdir -p "$out"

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

git rev-parse HEAD >"$out/commit.txt"
git rev-parse "$baseline" >"$out/baseline-commit.txt"

# #60's records ran on the scenarios its own script writes, so rebuild them here to grade against.
step scenarios uv run --frozen python evidence/60/make_policy.py scenarios/dev/8k \
  "$out/scenarios/changed" "$out/scenarios/known"

# Drive: grade the 192 runs with 8 sampled decodes each, then estimate both outcomes.
step grade uv run --frozen evn-grade grade --scenarios "$out/scenarios/changed" \
  --runs evidence/60/run/changed --out "$out/graded" --by cell
step estimate-greedy uv run --frozen evn-analyze estimate --grades "$out/graded/grades.csv" \
  --out "$out/estimates/greedy"
step estimate-all uv run --frozen evn-analyze estimate --grades "$out/graded/grades.csv" \
  --decodes all --out "$out/estimates/all"

# The same records graded and estimated at the baseline commit, which writes no sampled rows at
# all. The greedy estimates have to come back byte-identical to it.
worktree="${BASELINE_WORKTREE:-$(mktemp -d)/baseline}"
git worktree add --detach "$worktree" "$baseline" >/dev/null 2>&1
here="$(pwd)"
step baseline bash -c "cd '$worktree' &&
  uv run --frozen evn-grade grade --scenarios '$here/$out/scenarios/changed' \
    --runs '$here/evidence/60/run/changed' --out '$here/$out/baseline/graded' --by cell &&
  uv run --frozen evn-analyze estimate --grades '$here/$out/baseline/graded/grades.csv' \
    --out '$here/$out/baseline/estimates'"
git worktree remove --force "$worktree"

# Pass conditions, the planted known answer and both must-fail inputs, on the drive's output.
step check-gate uv run --frozen python evidence/103/check_gate.py "$out"

step checks bash -c 'uv run --frozen pytest -q && uv run --frozen ruff check . &&
  uv run --frozen ruff format --check . && uv run --frozen mypy'
