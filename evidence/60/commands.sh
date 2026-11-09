#!/usr/bin/env bash
# Gate for issue #60, run from the repo root after signing in to the Colab CLI.
# Runs the 8K dev batch with the stronger self-completion line, and 12 unchanged scenarios for the
# known answer, syncing records to the Mac. Stops the runtime, then grades with the #17 grader.
set -uo pipefail

out="${1:-evidence/60/run}"
session="${EVN_GATE_SESSION:-evn-gate-60}"
grader_commit="${GRADER_COMMIT:-f8ddd08}"
scratch="${PROBE_SCRATCH:-$(mktemp -d)}"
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
  evn_colab run --sync "probe-60/out-$name" "$out/$name" --sync-seconds 60 --timeout 3600 -- \
    uv run --frozen --group gpu evn-grid run --grid "configs/grids/$config.json" \
    --out "probe-60/out-$name" --sync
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
step remote-scenarios evn_colab run -- uv run --frozen python evidence/60/make_policy.py \
  scenarios/dev/8k probe-60/changed probe-60/known
step grid-changed grid changed policy-probe-8k
step grid-known grid known policy-known-8k

# Stop the runtime as soon as the records are local.
step colab-down evn_colab down
step sessions-after uv run --frozen --group colab colab sessions
step usage-after uv run --frozen --group colab colab usage

for name in changed known; do
  step "validate-$name" bash -c "uv run --frozen evn-validate --kind run-record $out/$name/records/*.json | tail -n 1"
done

# The same scenarios locally, to grade against and to check the change.
step local-scenarios uv run --frozen python evidence/60/make_policy.py scenarios/dev/8k \
  "$scratch/changed" "$scratch/known"

worktree="${GRADER_WORKTREE:-$(mktemp -d)/grader}"
git worktree add --detach "$worktree" "$grader_commit" >/dev/null 2>&1
echo "$grader_commit" >"$out/grader-commit.txt"
here="$(pwd)"
step grade bash -c "cd '$worktree' && uv run --frozen evn-grade grade --scenarios '$scratch/changed' --runs '$here/$out/changed' --out '$here/$out/graded' --by variant"
git worktree remove --force "$worktree"

step check-gate uv run --frozen python evidence/60/check_gate.py "$out" "$scratch/changed"
