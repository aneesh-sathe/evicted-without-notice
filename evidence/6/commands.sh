#!/usr/bin/env bash
# Gate for issue #6, run from the repo root after signing in to the Colab CLI.
# Runs evidence/6/drive.sh on a fresh Colab A100 runtime, fetches the outputs and stops it.
set -uo pipefail

out="${1:-evidence/6/run}"
session="${EVN_GATE_SESSION:-evn-gate-6}"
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

step colab-up uv run --frozen --group colab evn-colab -s "$session" up --gpu A100
step usage-during uv run --frozen --group colab colab usage
step remote-gpu uv run --frozen --group colab evn-colab -s "$session" run -- nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
step remote-lock-check uv run --frozen --group colab evn-colab -s "$session" run -- uv sync --locked --group gpu --dry-run
step remote-drive uv run --frozen --group colab evn-colab -s "$session" run -- bash evidence/6/drive.sh configs/grids/fixture-gate.json gate-out
step remote-archive uv run --frozen --group colab evn-colab -s "$session" run -- tar -czf gate-out.tar.gz gate-out
step fetch-outputs uv run --frozen --group colab evn-colab -s "$session" fetch gate-out.tar.gz "$out/gate-out.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down uv run --frozen --group colab evn-colab -s "$session" down
step sessions-after uv run --frozen --group colab colab sessions

tar -xzf "$out/gate-out.tar.gz" -C "$out" && rm "$out/gate-out.tar.gz"
step validate-records bash -c "uv run --frozen evn-validate --kind run-record $out/gate-out/resumed/records/*.json"
step validate-manifest uv run --frozen evn-validate --kind manifest "$out/gate-out/resumed/manifest.json"
step check-gate uv run --frozen python evidence/6/check_gate.py "$out"
