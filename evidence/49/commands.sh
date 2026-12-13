#!/usr/bin/env bash
# Gate for issue #49, run from the repo root after signing in to the Colab CLI.
# Runs evidence/49/drive.sh on a fresh Colab A100 runtime, fetches the outputs and stops it.
set -uo pipefail

out="${1:-evidence/49/run}"
session="${EVN_GATE_SESSION:-evn-gate-49}"
mkdir -p "$out"

# Never leave a runtime spending credits, whatever happens below.
stop_runtime() { uv run --frozen --group colab evn-colab -s "$session" down >/dev/null 2>&1 || true; }
trap stop_runtime EXIT

step() {
  local name="$1"
  shift
  echo "== $name: $*"
  {
    echo "\$ $*"
    "$@"
    echo "exit $?"
  } 2>&1 | tee "$out/$name.txt" | tail -n 6
}

git rev-parse HEAD >"$out/commit.txt"

step usage-before uv run --frozen --group colab colab usage
step colab-up uv run --frozen --group colab evn-colab -s "$session" up --gpu A100
step usage-during uv run --frozen --group colab colab usage
step remote-gpu uv run --frozen --group colab evn-colab -s "$session" run -- nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
step remote-lock-check uv run --frozen --group colab evn-colab -s "$session" run -- uv sync --locked --group gpu --dry-run
step remote-drive uv run --frozen --group colab evn-colab -s "$session" run --timeout 3000 -- bash evidence/49/drive.sh
step remote-archive uv run --frozen --group colab evn-colab -s "$session" run -- tar -czf probe-out.tar.gz probe-out grid-diff.txt
step fetch-outputs uv run --frozen --group colab evn-colab -s "$session" fetch probe-out.tar.gz "$out/probe-out.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down uv run --frozen --group colab evn-colab -s "$session" down
step sessions-after uv run --frozen --group colab colab sessions
step usage-after uv run --frozen --group colab colab usage

tar -xzf "$out/probe-out.tar.gz" -C "$out" && rm "$out/probe-out.tar.gz"
step check-gate uv run --frozen python evidence/49/check_gate.py "$out"
