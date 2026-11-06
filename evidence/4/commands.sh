#!/usr/bin/env bash
# Gate for issue #4, run from the repo root after signing in to the Colab CLI.
# Runs every compressor at each retention fraction on a fresh Colab A100 runtime, then stops it.
set -uo pipefail

out="${1:-evidence/4/run}"
session="${EVN_GATE_SESSION:-evn-gate-4}"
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

# Drive: every compressor at r=1.0, 0.5 and 0.25 on the three fixtures.
step remote-compress uv run --frozen --group colab evn-colab -s "$session" run -- uv run --frozen --group gpu evn-run compress --out compress
step remote-parity uv run --frozen --group colab evn-colab -s "$session" run -- uv run --frozen --group gpu evn-run parity --out parity.json

# Must fail: r passed where kvpress expects the fraction removed is caught by the retained-bytes check.
step remote-on-model uv run --frozen --group colab evn-colab -s "$session" run -- uv run --frozen --group gpu python evidence/4/check_on_model.py on-model.json

step remote-archive uv run --frozen --group colab evn-colab -s "$session" run -- tar -czf gate-outputs.tar.gz compress parity.json on-model.json
step fetch-outputs uv run --frozen --group colab evn-colab -s "$session" fetch gate-outputs.tar.gz "$out/gate-outputs.tar.gz"

# Stop the runtime as soon as the outputs are local.
step colab-down uv run --frozen --group colab evn-colab -s "$session" down
step sessions-after uv run --frozen --group colab colab sessions

tar -xzf "$out/gate-outputs.tar.gz" -C "$out" && rm "$out/gate-outputs.tar.gz"
step validate-records bash -c "uv run --frozen evn-validate --kind run-record $out/compress/*.record.json"
step check-gate uv run --frozen python evidence/4/check_gate.py "$out"
