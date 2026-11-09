#!/usr/bin/env bash
# Gate for issue #29, run from the repo root after signing in to the Colab CLI.
# Runs full KV on the #13 dev batch at 8K and 4K, and the 8K batch again with an 8-token budget,
# syncing every record to the Mac. Stops the runtime, then grades the records with the #17 grader.
set -uo pipefail

out="${1:-evidence/29/run}"
session="${EVN_GATE_SESSION:-evn-gate-29}"
grader_commit="${GRADER_COMMIT:-f8ddd08}"
mkdir -p "$out"

evn_colab() { uv run --frozen --group colab evn-colab -s "$session" "$@"; }
stop_runtime() { evn_colab down >/dev/null 2>&1 || true; }
trap stop_runtime EXIT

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

grid() {
  local name="$1" config="$2"
  evn_colab run --sync "$name" "$out/$name" --sync-seconds 60 --timeout 3000 -- \
    uv run --frozen --group gpu evn-grid run --grid "configs/grids/$config.json" --out "$name" --sync
}

git rev-parse HEAD >"$out/commit.txt"
step usage-before uv run --frozen --group colab colab usage
step colab-up evn_colab up
if ! grep -qx "exit 0" "$out/colab-up.txt"; then
  echo "no runtime came up; stopping before any grid runs"
  exit 1
fi
step remote-gpu evn_colab run -- nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
step usage-during uv run --frozen --group colab colab usage
step grid-8k grid dev-8k dev-8k-full-kv
step grid-4k grid dev-4k dev-4k-full-kv
step grid-tiny grid tiny dev-8k-tiny-budget

# Stop the runtime as soon as the records are local.
step colab-down evn_colab down
step sessions-after uv run --frozen --group colab colab sessions
step usage-after uv run --frozen --group colab colab usage

for name in dev-8k dev-4k tiny; do
  step "validate-$name" bash -c "uv run --frozen evn-validate --kind run-record $out/$name/records/*.json | tail -n 1"
done

# Grade with the #17 grader at a pinned commit, from a worktree outside the checkout.
worktree="${GRADER_WORKTREE:-$(mktemp -d)/grader}"
git worktree add --detach "$worktree" "$grader_commit" >/dev/null 2>&1
echo "$grader_commit" >"$out/grader-commit.txt"
here="$(pwd)"
for length in 8k 4k; do
  step "grade-$length" bash -c "cd '$worktree' && uv run --frozen evn-grade grade --scenarios '$here/scenarios/dev/$length' --runs '$here/$out/dev-$length' --out '$here/$out/graded-$length' --by variant"
done
git worktree remove --force "$worktree"

step check-gate uv run --frozen python evidence/29/check_gate.py "$out"
