#!/usr/bin/env bash
# Gate for issue #7, run from the repo root after signing in to the Colab CLI.
# Runs evidence/7/drive.sh on a fresh Colab A100 runtime, fetches the outputs and stops it.
set -uo pipefail

out="${1:-evidence/7/run}"
session="${EVN_GATE_SESSION:-evn-gate-7}"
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
step remote-drive uv run --frozen --group colab evn-colab -s "$session" run --timeout 1800 -- bash evidence/7/drive.sh
step remote-archive uv run --frozen --group colab evn-colab -s "$session" run -- tar -czf margin-out.tar.gz margin-out
step fetch-outputs uv run --frozen --group colab evn-colab -s "$session" fetch margin-out.tar.gz "$out/margin-out.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down uv run --frozen --group colab evn-colab -s "$session" down
step sessions-after uv run --frozen --group colab colab sessions
step usage-after uv run --frozen --group colab colab usage

tar -xzf "$out/margin-out.tar.gz" -C "$out" && rm "$out/margin-out.tar.gz"
step check-gate uv run --frozen python evidence/7/check_gate.py "$out"
